from flask import Flask, request, jsonify, render_template_string
import os
import subprocess
import sys
import json
import shutil
import zipfile
import time
import psutil
from datetime import datetime

app = Flask(__name__)

# ============================================
# CONFIGURATION
# ============================================
UPLOAD_FOLDER = 'uploads'
BOTS_FOLDER = 'bots'
PROCESSES_FILE = 'processes.json'
os.makedirs(UPLOAD_FOLDER, exist_ok=True)
os.makedirs(BOTS_FOLDER, exist_ok=True)

running_processes = {}

# ============================================
# HTML TEMPLATE (from above)
# ============================================
# Paste the entire HTML_TEMPLATE here
# (I've included it in the HTML section above)

# ============================================
# HELPERS
# ============================================
def load_processes():
    if os.path.exists(PROCESSES_FILE):
        try:
            with open(PROCESSES_FILE, 'r') as f:
                return json.load(f)
        except:
            return {}
    return {}

def save_processes(processes):
    with open(PROCESSES_FILE, 'w') as f:
        json.dump(processes, f, indent=2)

def get_bots():
    processes = load_processes()
    bots = []
    for bot_id, info in processes.items():
        running = False
        if 'pid' in info:
            try:
                proc = psutil.Process(info['pid'])
                running = proc.is_running()
            except:
                running = False
        bots.append({
            'id': bot_id,
            'name': info.get('name', 'Unknown'),
            'file': info.get('file', 'Unknown'),
            'owner_id': info.get('owner_id', 'N/A'),
            'running': running,
            'pid': info.get('pid')
        })
    return bots

# ============================================
# ROUTES
# ============================================
@app.route('/')
def home():
    return render_template_string(HTML_TEMPLATE)

@app.route('/upload', methods=['POST'])
def upload_file():
    if 'file' not in request.files:
        return jsonify({'success': False, 'error': 'No file uploaded'})
    
    file = request.files['file']
    if file.filename == '':
        return jsonify({'success': False, 'error': 'No file selected'})
    
    filename = file.filename
    filepath = os.path.join(UPLOAD_FOLDER, filename)
    file.save(filepath)
    
    # If zip, extract
    if filename.endswith('.zip'):
        try:
            with zipfile.ZipFile(filepath, 'r') as zip_ref:
                zip_ref.extractall(UPLOAD_FOLDER)
            os.remove(filepath)
            return jsonify({'success': True, 'message': 'ZIP extracted successfully'})
        except Exception as e:
            return jsonify({'success': False, 'error': str(e)})
    
    return jsonify({'success': True, 'message': 'File uploaded successfully'})

@app.route('/deploy', methods=['POST'])
def deploy_bot():
    try:
        name = request.form.get('name')
        token = request.form.get('token')
        owner_id = request.form.get('owner')
        
        if not name or not token:
            return jsonify({'success': False, 'error': 'Name and token required'})
        
        # Find uploaded file
        files = os.listdir(UPLOAD_FOLDER)
        py_files = [f for f in files if f.endswith('.py')]
        
        if not py_files:
            return jsonify({'success': False, 'error': 'No Python file found. Upload a .py file first.'})
        
        file_name = py_files[0]
        src_path = os.path.join(UPLOAD_FOLDER, file_name)
        
        # Create bot folder
        bot_id = f"bot_{int(time.time())}"
        bot_folder = os.path.join(BOTS_FOLDER, bot_id)
        os.makedirs(bot_folder, exist_ok=True)
        
        # Copy file
        dest_path = os.path.join(bot_folder, file_name)
        shutil.copy(src_path, dest_path)
        
        # Create token file
        with open(os.path.join(bot_folder, 'token.txt'), 'w') as f:
            f.write(token)
        
        # Save process info
        processes = load_processes()
        processes[bot_id] = {
            'name': name,
            'file': file_name,
            'owner_id': owner_id,
            'token': token,
            'folder': bot_folder,
            'pid': None,
            'started_at': datetime.now().isoformat()
        }
        save_processes(processes)
        
        # Clean upload folder
        os.remove(src_path)
        
        return jsonify({'success': True, 'bot_id': bot_id, 'message': 'Bot deployed successfully'})
        
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)})

@app.route('/bots', methods=['GET'])
def list_bots():
    bots = get_bots()
    return jsonify({'bots': bots})

@app.route('/start/<bot_id>', methods=['POST'])
def start_bot(bot_id):
    try:
        processes = load_processes()
        if bot_id not in processes:
            return jsonify({'success': False, 'error': 'Bot not found'})
        
        info = processes[bot_id]
        bot_folder = info['folder']
        file_name = info['file']
        token = info['token']
        
        # Check if already running
        if 'pid' in info:
            try:
                proc = psutil.Process(info['pid'])
                if proc.is_running():
                    return jsonify({'success': False, 'error': 'Bot already running'})
            except:
                pass
        
        # Build the bot script with token injection
        script_path = os.path.join(bot_folder, file_name)
        
        # Create a wrapper that injects the token
        wrapper_path = os.path.join(bot_folder, 'wrapper.py')
        with open(wrapper_path, 'w') as f:
            f.write(f'''
import os
import sys
os.environ['BOT_TOKEN'] = '{token}'
os.environ['OWNER_ID'] = '{info.get("owner_id", "970170999")}'

# Run the actual bot
with open('{script_path}', 'r') as bot_file:
    exec(bot_file.read())
''')
        
        # Start process
        proc = subprocess.Popen(
            [sys.executable, wrapper_path],
            cwd=bot_folder,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            bufsize=1
        )
        
        info['pid'] = proc.pid
        info['started_at'] = datetime.now().isoformat()
        processes[bot_id] = info
        save_processes(processes)
        
        return jsonify({'success': True, 'pid': proc.pid})
        
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)})

@app.route('/stop/<bot_id>', methods=['POST'])
def stop_bot(bot_id):
    try:
        processes = load_processes()
        if bot_id not in processes:
            return jsonify({'success': False, 'error': 'Bot not found'})
        
        info = processes[bot_id]
        if 'pid' in info:
            try:
                proc = psutil.Process(info['pid'])
                proc.terminate()
                proc.wait(timeout=5)
            except:
                try:
                    proc.kill()
                except:
                    pass
        
        info['pid'] = None
        processes[bot_id] = info
        save_processes(processes)
        
        return jsonify({'success': True})
        
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)})

@app.route('/delete/<bot_id>', methods=['DELETE'])
def delete_bot(bot_id):
    try:
        processes = load_processes()
        if bot_id not in processes:
            return jsonify({'success': False, 'error': 'Bot not found'})
        
        # Stop if running
        info = processes[bot_id]
        if 'pid' in info:
            try:
                proc = psutil.Process(info['pid'])
                proc.terminate()
                proc.wait(timeout=5)
            except:
                pass
        
        # Delete folder
        bot_folder = info.get('folder')
        if bot_folder and os.path.exists(bot_folder):
            shutil.rmtree(bot_folder)
        
        del processes[bot_id]
        save_processes(processes)
        
        return jsonify({'success': True})
        
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)})

if __name__ == '__main__':
    port = int(os.environ.get('PORT', 5000))
    app.run(host='0.0.0.0', port=port)
