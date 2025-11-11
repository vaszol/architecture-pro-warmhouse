from fastapi import FastAPI, HTTPException
from fastapi.responses import JSONResponse
import stomp
import json
import time
import traceback
import uuid
import threading
from typing import Dict, Optional
from contextlib import contextmanager

app = FastAPI()

# Конфигурация ActiveMQ
# ACTIVEMQ_HOST = 'localhost'
ACTIVEMQ_HOST = 'activemq'
ACTIVEMQ_PORT = 61613
ACTIVEMQ_USERNAME = 'admin'
ACTIVEMQ_PASSWORD = 'admin'
COMMAND_QUEUE = '/queue/device_commands'
RESPONSE_QUEUE = '/queue/device_responses'

pending_responses: Dict[str, dict] = {}
response_lock = threading.Lock()

class ResponseListener(stomp.ConnectionListener):
    def on_message(self, frame):
        try:
            message_data = json.loads(frame.body)
            correlation_id = message_data.get('correlation_id')

            if correlation_id:
                with response_lock:
                    if correlation_id in pending_responses:
                        pending_responses[correlation_id]["received"] = True
                        pending_responses[correlation_id]["data"] = message_data
                        print(f"Response received for correlation_id: {correlation_id}")
                    else:
                        print(f"Received response for unknown correlation_id: {correlation_id}")
            else:
                print("Received message without correlation_id")

        except Exception as e:
            print(f"Error processing response message: {e}")

    def on_error(self, frame):
        print(f"ActiveMQ error: {frame.body}")

    def on_disconnected(self):
        print("Disconnected from ActiveMQ")

class ActiveMQClient:
    def __init__(self):
        self.conn = None
        self.is_connected = False
        self.listener = None
        self.connection_lock = threading.Lock()

    def connect(self):
        with self.connection_lock:
            if self.is_connected and self.conn and self.conn.is_connected():
                return True

            try:
                print(f"Attempting to connect to ActiveMQ at {ACTIVEMQ_HOST}:{ACTIVEMQ_PORT}")

                # Закрываем старое соединение если есть
                if self.conn:
                    try:
                        self.conn.disconnect()
                    except:
                        pass

                # Создаем новое соединение
                self.conn = stomp.Connection(
                    [(ACTIVEMQ_HOST, ACTIVEMQ_PORT)],
                    heartbeats=(4000, 4000)
                )
                self.listener = ResponseListener()
                self.conn.set_listener('', self.listener)

                self.conn.connect(ACTIVEMQ_USERNAME, ACTIVEMQ_PASSWORD, wait=True)

                # Подписываемся на очередь ответов
                self.conn.subscribe(destination=RESPONSE_QUEUE, id=1, ack='auto')

                self.is_connected = True
                print("Successfully connected to ActiveMQ and subscribed to response queue")
                return True

            except Exception as e:
                print(f"Failed to connect to ActiveMQ: {e}")
                print(f"Error details: {traceback.format_exc()}")
                self.is_connected = False
                self.conn = None
                return False

    def check_connection(self):
        """Проверяет активность соединения"""
        try:
            if (self.conn and
                    self.is_connected and
                    hasattr(self.conn, 'is_connected') and
                    self.conn.is_connected()):
                return True
            else:
                self.is_connected = False
                return False
        except:
            self.is_connected = False
            return False

    def send_command(self, device_id: int, action: str, device_type: str, correlation_id: str = None):
        if not self.check_connection():
            if not self.connect():
                return None

        try:
            command_data = {
                "device_id": device_id,
                "device_type": device_type,
                "action": action,
                "timestamp": time.time(),
                "source": "smart_iron"
            }

            # Добавляем correlation_id только для команд, требующих ответа
            if action == "get_status":
                command_data["correlation_id"] = correlation_id or str(uuid.uuid4())
                command_data["response_queue"] = RESPONSE_QUEUE

            message = json.dumps(command_data)
            self.conn.send(body=message, destination=COMMAND_QUEUE)
            print(f"Command sent to ActiveMQ: Device {device_id} ({device_type}) - {action}")

            # Возвращаем correlation_id только для get_status команд
            return command_data.get("correlation_id")

        except Exception as e:
            print(f"Failed to send command: {e}")
            print(f"Error details: {traceback.format_exc()}")
            self.is_connected = False
            return None

    def wait_for_response(self, correlation_id: str, timeout: int = 10):
        """Ожидает ответ в течение timeout секунд"""
        start_time = time.time()

        with response_lock:
            pending_responses[correlation_id] = {"received": False, "data": None}

        try:
            while time.time() - start_time < timeout:
                with response_lock:
                    if pending_responses[correlation_id]["received"]:
                        response_data = pending_responses[correlation_id]["data"]
                        del pending_responses[correlation_id]
                        return response_data

                time.sleep(0.1)  # Небольшая пауза между проверками

            # Таймаут превышен
            with response_lock:
                if correlation_id in pending_responses:
                    del pending_responses[correlation_id]

            return None

        except Exception as e:
            print(f"Error waiting for response: {e}")
            with response_lock:
                if correlation_id in pending_responses:
                    del pending_responses[correlation_id]
            return None

# Глобальный клиент ActiveMQ
activemq_client = ActiveMQClient()

@app.on_event("startup")
def startup_event():
    """Подключаемся к ActiveMQ при запуске приложения"""
    activemq_client.connect()

@app.get("/health")
def health_check():
    try:
        activemq_healthy = activemq_client.check_connection()
        if not activemq_healthy:
            activemq_healthy = activemq_client.connect()

        status = "healthy" if activemq_healthy else "degraded"

        response_data = {
            "status": status,
            "service": "smart_iron",
            "timestamp": time.time(),
            "activemq_connected": activemq_healthy,
            "activemq_host": ACTIVEMQ_HOST,
            "activemq_port": ACTIVEMQ_PORT
        }

        return JSONResponse(
            content=response_data,
            status_code=200 if activemq_healthy else 503
        )

    except Exception as e:
        print(f"Health check error: {e}")
        return JSONResponse(
            content={
                "status": "unhealthy",
                "service": "smart_iron",
                "error": str(e),
                "timestamp": time.time()
            },
            status_code=503
        )

@app.post("/devices/{device_type}/{device_id}/toggle")
def toggle_device(device_type: str, device_id: int):
    """Переключить устройство (розетку или лампочку) - вкл/выкл"""

    # Проверяем допустимые типы устройств
    if device_type not in ['socket', 'light']:
        raise HTTPException(
            status_code=400,
            detail="Device type must be 'socket' or 'light'"
        )
    success = activemq_client.send_command(device_id, "toggle", device_type) is not None

    if success:
        return {
            "status": "success",
            "message": f"{device_type.capitalize()} device {device_id} toggle command sent",
            "device_id": device_id,
            "device_type": device_type,
            "action": "toggle"
        }
    else:
        raise HTTPException(
            status_code=503,
            detail="ActiveMQ unavailable - failed to send toggle command"
        )


@app.get("/devices/{device_type}/{device_id}/status")
def get_device_status(device_type: str, device_id: int):
    """Запросить состояние устройства (розетки или лампочки)"""

    # Проверяем допустимые типы устройств
    if device_type not in ['socket', 'light']:
        raise HTTPException(
            status_code=400,
            detail="Device type must be 'socket' or 'light'"
        )

    correlation_id = activemq_client.send_command(device_id, "get_status", device_type)
    if not correlation_id:
        raise HTTPException(
            status_code=503,
            detail="ActiveMQ unavailable"
        )

    # Ждем ответ в течение 10 секунд
    response = activemq_client.wait_for_response(correlation_id, timeout=10)

    if response:
        return {
            "status": "success",
            "message": f"Status received for {device_type} device {device_id}",
            "device_id": device_id,
            "device_type": device_type,
            "action": "get_status",
            "device_status": response.get('status'),
            "device_data": response.get('data', {}),
            "correlation_id": correlation_id
        }
    else:
        return {
            "status": "timeout",
            "message": "Не дождались ответа, попробуйте позже",
            "device_id": device_id,
            "device_type": device_type,
            "action": "get_status",
            "correlation_id": correlation_id
        }

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8082)