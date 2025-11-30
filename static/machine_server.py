# machine_server.py
# Simple machine simulator + REST API + Socket.IO telemetry

from flask import Flask, jsonify, request, send_from_directory
from flask_socketio import SocketIO, emit
import threading, time, random, os

app = Flask(__name__, static_folder='static')
socketio = SocketIO(app, cors_allowed_origins="*")

# Machine state
machine = {
    "running": False,
    "speed": 0,        # 0-100
    "rpm": 0.0,
    "temperature": 25.0,
    "last_error": None
}
_state_lock = threading.Lock()

@app.route('/')
def index():
    return send_from_directory('static', 'index.html')

# REST endpoints
@app.route('/api/status', methods=['GET'])
def get_status():
    with _state_lock:
        return jsonify(machine)

@app.route('/api/command', methods=['POST'])
def command():
    data = request.json or {}
    cmd = data.get('cmd')
    arg = data.get('arg')
    with _state_lock:
        if cmd == 'start':
            machine['running'] = True
            machine['last_error'] = None
        elif cmd == 'stop':
            machine['running'] = False
            machine['speed'] = 0
        elif cmd == 'set_speed':
            try:
                v = float(arg)
                machine['speed'] = max(0, min(100, v))
            except Exception as e:
                machine['last_error'] = f"bad speed: {e}"
                return jsonify({'ok': False, 'error': machine['last_error']}), 400
        else:
            return jsonify({'ok': False, 'error': 'unknown command'}), 400
        return jsonify({'ok': True, 'state': machine})

# WebSocket connect
@socketio.on('connect')
def on_connect():
    with _state_lock:
        emit('status', machine)

# Background thread: simulate telemetry and broadcast
def telemetry_loop():
    while True:
        time.sleep(0.5)
        with _state_lock:
            if machine['running']:
                # RPM proportional to speed with noise
                target_rpm = machine['speed'] * 60  # example: scale
                machine['rpm'] += (target_rpm - machine['rpm']) * 0.1
                # temperature rises slightly with speed
                machine['temperature'] += 0.02 * machine['speed']/10.0 + random.uniform(-0.05, 0.05)
            else:
                # cooldown
                machine['rpm'] *= 0.9
                machine['temperature'] += (25.0 - machine['temperature']) * 0.05

            # occasional random fault when running very fast
            if machine['running'] and machine['speed'] > 95 and random.random() < 0.001:
                machine['last_error'] = "Overload detected"
                machine['running'] = False
                machine['speed'] = 0

            # clamp values
            machine['temperature'] = max(20.0, min(120.0, machine['temperature']))
            machine['rpm'] = max(0.0, machine['rpm'])

            # emit telemetry
            socketio.emit('telemetry', {
                'rpm': round(machine['rpm'], 2),
                'temperature': round(machine['temperature'], 2),
                'running': machine['running'],
                'speed': machine['speed'],
                'last_error': machine['last_error']
            })

if __name__ == '__main__':
    # ensure static folder exists
    if not os.path.exists('static'):
        os.makedirs('static')
    # start telemetry thread
    t = threading.Thread(target=telemetry_loop, daemon=True)
    t.start()
    # run server
    print("Starting machine server on http://0.0.0.0:5000")
    socketio.run(app, host='0.0.0.0', port=5000)
