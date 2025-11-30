# machine_server.py
# Production-ready machine simulator (Flask + Flask-SocketIO + eventlet)
import os
import logging
from logging.handlers import RotatingFileHandler
from flask import Flask, jsonify, request, send_from_directory
from flask_socketio import SocketIO, emit
import threading, time, random

# Optional: monkey-patch for eventlet if present
try:
    import eventlet
    eventlet.monkey_patch()
except Exception:
    eventlet = None

# Config
HOST = os.environ.get("HOST", "0.0.0.0")
PORT = int(os.environ.get("PORT", "5000"))
TELEMETRY_INTERVAL = float(os.environ.get("TELEMETRY_INTERVAL", "0.5"))
LOG_FILE = os.environ.get("LOG_FILE", "/var/log/machine_server.log")

app = Flask(__name__, static_folder='static', static_url_path='/static')
socketio = SocketIO(app, cors_allowed_origins="*", async_mode='eventlet' if eventlet else None)

# Logging
logger = logging.getLogger("machine_server")
logger.setLevel(logging.INFO)
if not logger.handlers:
    handler = RotatingFileHandler(LOG_FILE, maxBytes=5*1024*1024, backupCount=3)
    formatter = logging.Formatter('%(asctime)s %(levelname)s: %(message)s')
    handler.setFormatter(formatter)
    logger.addHandler(handler)
    # also log to console
    console = logging.StreamHandler()
    console.setFormatter(formatter)
    logger.addHandler(console)

logger.info("Starting machine_server...")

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
    # Serve the dashboard
    return send_from_directory('static', 'index.html')

# REST endpoints
@app.route('/api/status', methods=['GET'])
def get_status():
    with _state_lock:
        logger.debug("Status requested")
        return jsonify(machine)

@app.route('/api/command', methods=['POST'])
def command():
    data = request.json or {}
    cmd = data.get('cmd')
    arg = data.get('arg')
    with _state_lock:
        logger.info("Command received: %s %s", cmd, arg)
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
                logger.warning("Bad speed argument: %s", e)
                return jsonify({'ok': False, 'error': machine['last_error']}), 400
        else:
            logger.warning("Unknown command: %s", cmd)
            return jsonify({'ok': False, 'error': 'unknown command'}), 400
        return jsonify({'ok': True, 'state': machine})

# WebSocket connect
@socketio.on('connect')
def on_connect():
    with _state_lock:
        logger.info("Client connected")
        emit('status', machine)

# Background thread: simulate telemetry and broadcast
def telemetry_loop():
    logger.info("Telemetry loop started, interval=%s", TELEMETRY_INTERVAL)
    while True:
        time.sleep(TELEMETRY_INTERVAL)
        with _state_lock:
            if machine['running']:
                # RPM proportional to speed with simple smoothing
                target_rpm = machine['speed'] * 60  # example scale
                machine['rpm'] += (target_rpm - machine['rpm']) * 0.12
                # temperature rises slightly with speed
                machine['temperature'] += 0.02 * (machine['speed'] / 10.0) + random.uniform(-0.05, 0.05)
            else:
                # cooldown
                machine['rpm'] *= 0.88
                machine['temperature'] += (25.0 - machine['temperature']) * 0.06

            # occasional random fault when running at very high speed
            if machine['running'] and machine['speed'] > 95 and random.random() < 0.0015:
                machine['last_error'] = "Overload detected"
                machine['running'] = False
                machine['speed'] = 0
                logger.error("Overload detected; stopping machine")

            # clamp values
            machine['temperature'] = max(20.0, min(120.0, machine['temperature']))
            machine['rpm'] = max(0.0, machine['rpm'])

            payload = {
                'rpm': round(machine['rpm'], 2),
                'temperature': round(machine['temperature'], 2),
                'running': machine['running'],
                'speed': machine['speed'],
                'last_error': machine['last_error']
            }

            # emit telemetry to all connected clients
            try:
                socketio.emit('telemetry', payload)
            except Exception as e:
                logger.exception("Failed to emit telemetry: %s", e)

if __name__ == '__main__':
    # start telemetry thread
    t = threading.Thread(target=telemetry_loop, daemon=True)
    t.start()
    logger.info("Running on %s:%s", HOST, PORT)
    # Use eventlet if available for production concurrency
    socketio.run(app, host=HOST, port=PORT)
