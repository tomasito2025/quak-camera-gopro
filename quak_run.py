import asyncio, logging
logging.basicConfig(level=logging.INFO, format='%(asctime)s %(message)s')
from quak.camera.state import CameraState
from quak.ble.server import create_ble_server
from quak.wifi.server import HTTPServer

async def main():
    cam = CameraState()
    ble = create_ble_server(cam, force_sim=True)
    http = HTTPServer(cam, host='0.0.0.0', port=8080)
    await ble.start()
    await http.start()
    print('QUAK UP', flush=True)
    await asyncio.sleep(999999)

asyncio.run(main())
