from flask import Flask, render_template, request, jsonify, send_file
import subprocess
import os
import uuid
import time
from pathlib import Path

app = Flask(__name__)
app.config['SECRET_KEY'] = os.environ.get('SECRET_KEY', 'roblox-audio-tool-2025')
app.config['MAX_CONTENT_LENGTH'] = 100 * 1024 * 1024  # 100MB max

UPLOAD_FOLDER = os.path.join(os.path.dirname(__file__), 'uploads')
PROCESSED_FOLDER = os.path.join(os.path.dirname(__file__), 'processed')
os.makedirs(UPLOAD_FOLDER, exist_ok=True)
os.makedirs(PROCESSED_FOLDER, exist_ok=True)

# Auto cleanup old files (> 1 hour)
def cleanup_old_files():
    now = time.time()
    for folder in [UPLOAD_FOLDER, PROCESSED_FOLDER]:
        for f in os.listdir(folder):
            filepath = os.path.join(folder, f)
            if os.path.isfile(filepath):
                if now - os.path.getmtime(filepath) > 3600:  # 1 hour
                    try:
                        os.remove(filepath)
                    except:
                        pass

@app.route('/')
def index():
    cleanup_old_files()
    return render_template('index.html')

@app.route('/health')
def health():
    return jsonify({'status': 'ok'})

# ===================== YOUTUBE DOWNLOAD =====================
@app.route('/api/youtube-download', methods=['POST'])
def youtube_download():
    data = request.json
    url = data.get('url', '').strip()
    
    if not url:
        return jsonify({'error': 'URL tidak boleh kosong'}), 400

    try:
        filename = f"yt_{uuid.uuid4().hex[:8]}"
        output_path = os.path.join(UPLOAD_FOLDER, filename)
        
        cmd = [
            'yt-dlp',
            '-x',
            '--audio-format', 'mp3',
            '--audio-quality', '5',
            '-o', output_path + '.%(ext)s',
            '--no-playlist',
            '--max-filesize', '50M',
            '--no-warnings',
            url
        ]
        
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
        
        mp3_file = output_path + '.mp3'
        if os.path.exists(mp3_file):
            duration = get_audio_duration(mp3_file)
            file_size = os.path.getsize(mp3_file)
            
            return jsonify({
                'success': True,
                'filename': filename + '.mp3',
                'duration': duration,
                'file_size': file_size
            })
        else:
            error_msg = result.stderr[:300] if result.stderr else 'Unknown error'
            return jsonify({'error': f'Download gagal: {error_msg}'}), 500
            
    except subprocess.TimeoutExpired:
        return jsonify({'error': 'Download timeout (> 2 menit)'}), 500
    except Exception as e:
        return jsonify({'error': str(e)}), 500

def get_audio_duration(filepath):
    """Get audio duration using ffprobe"""
    try:
        cmd = ['ffprobe', '-v', 'error', '-show_entries', 'format=duration',
               '-of', 'default=noprint_wrappers=1:nokey=1', filepath]
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=10)
        return round(float(result.stdout.strip()), 2)
    except:
        return 0

# ===================== FILE UPLOAD =====================
@app.route('/api/upload-file', methods=['POST'])
def upload_file():
    if 'file' not in request.files:
        return jsonify({'error': 'Tidak ada file'}), 400
    
    files_info = []
    for file in request.files.getlist('file'):
        if file.filename:
            safe_name = f"{uuid.uuid4().hex[:8]}_{file.filename}"
            filepath = os.path.join(UPLOAD_FOLDER, safe_name)
            file.save(filepath)
            
            duration = get_audio_duration(filepath)
            file_size = os.path.getsize(filepath)
            
            files_info.append({
                'filename': safe_name,
                'original_name': file.filename,
                'duration': duration,
                'file_size': file_size
            })
    
    return jsonify({'success': True, 'files': files_info})

# ===================== PROCESS AUDIO =====================
@app.route('/api/process-audio', methods=['POST'])
def process_audio():
    data = request.json
    filename = data.get('filename', '')
    speed = float(data.get('speed', 1.0))
    pitch = int(data.get('pitch', 0))
    volume = float(data.get('volume', 100))
    
    input_path = os.path.join(UPLOAD_FOLDER, filename)
    if not os.path.exists(input_path):
        input_path = os.path.join(PROCESSED_FOLDER, filename)
    if not os.path.exists(input_path):
        return jsonify({'error': 'File tidak ditemukan'}), 404
    
    try:
        output_name = f"processed_{uuid.uuid4().hex[:8]}.ogg"
        output_path = os.path.join(PROCESSED_FOLDER, output_name)
        
        filters = []
        if speed != 1.0:
            # atempo range is 0.5 to 2.0, chain if needed
            s = speed
            while s > 2.0:
                filters.append("atempo=2.0")
                s /= 2.0
            while s < 0.5:
                filters.append("atempo=0.5")
                s /= 0.5
            if s != 1.0:
                filters.append(f"atempo={s}")
        
        if pitch != 0:
            pitch_factor = 2 ** (pitch / 12.0)
            filters.append(f"asetrate=44100*{pitch_factor},aresample=44100")
        
        if volume != 100:
            filters.append(f"volume={volume/100.0}")
        
        if filters:
            filter_str = ",".join(filters)
            cmd = ['ffmpeg', '-i', input_path, '-af', filter_str, '-ar', '44100', '-ac', '2', '-y', output_path]
        else:
            cmd = ['ffmpeg', '-i', input_path, '-ar', '44100', '-ac', '2', '-y', output_path]
        
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
        
        if os.path.exists(output_path):
            duration = get_audio_duration(output_path)
            file_size = os.path.getsize(output_path)
            return jsonify({
                'success': True,
                'processed_filename': output_name,
                'duration': duration,
                'file_size': file_size
            })
        else:
            return jsonify({'error': f'Processing gagal: {result.stderr[:200]}'}), 500
            
    except Exception as e:
        return jsonify({'error': str(e)}), 500

# ===================== PLAY / DOWNLOAD =====================
@app.route('/api/play/<filename>')
def play_audio(filename):
    for folder in [UPLOAD_FOLDER, PROCESSED_FOLDER]:
        filepath = os.path.join(folder, filename)
        if os.path.exists(filepath):
            return send_file(filepath, mimetype='audio/mpeg')
    return jsonify({'error': 'File tidak ditemukan'}), 404

@app.route('/api/export', methods=['POST'])
def export_audio():
    data = request.json
    filename = data.get('filename', '')
    format_type = data.get('format', 'ogg')
    
    for folder in [PROCESSED_FOLDER, UPLOAD_FOLDER]:
        input_path = os.path.join(folder, filename)
        if os.path.exists(input_path):
            break
    else:
        return jsonify({'error': 'File tidak ditemukan'}), 404
    
    try:
        output_name = f"export_{uuid.uuid4().hex[:8]}.{format_type}"
        output_path = os.path.join(PROCESSED_FOLDER, output_name)
        
        codec_map = {'mp3': 'libmp3lame', 'ogg': 'libvorbis', 'wav': 'pcm_s16le'}
        codec = codec_map.get(format_type, 'libvorbis')
        
        cmd = ['ffmpeg', '-i', input_path, '-c:a', codec, '-y', output_path]
        subprocess.run(cmd, capture_output=True, text=True, timeout=120)
        
        if os.path.exists(output_path):
            return send_file(output_path, as_attachment=True, download_name=f"audio_export.{format_type}")
        else:
            return jsonify({'error': 'Export gagal'}), 500
    except Exception as e:
        return jsonify({'error': str(e)}), 500

# ===================== ROBLOX UPLOAD =====================
@app.route('/api/upload-roblox', methods=['POST'])
def upload_to_roblox():
    import rblxopencloud
    
    data = request.json
    api_key = data.get('api_key', '')
    creator_id = data.get('creator_id', '')
    creator_type = data.get('creator_type', 'user')
    filenames = data.get('filenames', [])
    
    if not api_key or not creator_id or not filenames:
        return jsonify({'error': 'API Key, Creator ID, dan files wajib diisi'}), 400
    
    results = []
    
    try:
        if creator_type == 'user':
            creator = rblxopencloud.User(int(creator_id), api_key)
        else:
            creator = rblxopencloud.Group(int(creator_id), api_key)
        
        for fname in filenames:
            filepath = None
            for folder in [PROCESSED_FOLDER, UPLOAD_FOLDER]:
                fp = os.path.join(folder, fname)
                if os.path.exists(fp):
                    filepath = fp
                    break
            
            if not filepath:
                results.append({'filename': fname, 'status': 'error', 'message': 'File tidak ditemukan'})
                continue
            
            try:
                with open(filepath, "rb") as f:
                    asset = creator.upload_asset(
                        f,
                        rblxopencloud.AssetType.Audio,
                        Path(fname).stem,
                        "Uploaded via Roblox Audio Tool Web"
                    )
                
                try:
                    result = asset.wait()
                    if result:
                        results.append({
                            'filename': fname, 'status': 'success',
                            'asset_id': result.id,
                            'message': f'Berhasil! Asset ID: {result.id}'
                        })
                    else:
                        results.append({
                            'filename': fname, 'status': 'moderated',
                            'message': '⚠️ Audio terkena moderasi/copyright!'
                        })
                except Exception as wait_err:
                    error_msg = str(wait_err).lower()
                    if 'moderat' in error_msg or 'reject' in error_msg or 'copyright' in error_msg:
                        results.append({
                            'filename': fname, 'status': 'copyright',
                            'message': f'🚫 COPYRIGHT/MODERASI: {str(wait_err)[:150]}'
                        })
                    else:
                        results.append({
                            'filename': fname, 'status': 'pending',
                            'message': f'⏳ Pending: {str(wait_err)[:150]}'
                        })
                
                time.sleep(1)
            except Exception as e:
                error_msg = str(e).lower()
                status, msg = 'error', str(e)[:200]
                
                if 'copyright' in error_msg or 'moderat' in error_msg:
                    status, msg = 'copyright', f'🚫 COPYRIGHT: {str(e)[:150]}'
                elif 'rate' in error_msg or 'limit' in error_msg or '429' in error_msg:
                    status, msg = 'rate_limit', '⏰ Rate limit! Coba lagi nanti.'
                
                results.append({'filename': fname, 'status': status, 'message': msg})
    
    except Exception as e:
        return jsonify({'error': f'Koneksi gagal: {str(e)}'}), 500
    
    return jsonify({'results': results})

if __name__ == '__main__':
    port = int(os.environ.get('PORT', 5000))
    app.run(host='0.0.0.0', port=port, debug=False)