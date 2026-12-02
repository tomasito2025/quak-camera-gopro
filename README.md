# quak-camera 🎥

> Simulador de cámara GoPro compatible con **Open GoPro v2.0** — anuncia BLE, acepta emparejamiento desde iPhone y sirve la API HTTP exactamente como espera la app oficial.

```
pipx install "quak-camera[gui]"
quak-gui --sim
```

---

## Arquitectura real de una GoPro

```
iPhone GoPro App
      │
      │  1. BLE Scan → 0xFEA6 (GoPro Service UUID)
      │  2. Connect + SMP pairing
      │  3. Enable notifications (CCCD 0x2902)
      │  4. CMD_REQ write → WIFI_AP_ON  (b5f90072)
      │  5. Read SSID  (b5f90002) + Password (b5f90003)
      │  6. Connect to Wi-Fi AP  (SSID/password)
      │  7. HTTP GET http://10.5.5.9:8080/gopro/version
      │  8. HTTP GET /gopro/camera/state   (polling)
      │  9. HTTP POST /gopro/camera/shutter/start
      ▼
  GoPro Camera (10.5.5.9)
```

Quak implementa **ambos lados** del servidor:

| Capa | Protocolo | Implementación |
|------|-----------|----------------|
| BLE peripheral | GATT sobre `bless` | `quak/ble/server.py` |
| Wi-Fi AP HTTP | aiohttp en `:8080` | `quak/wifi/server.py` |
| Estado cámara | Máquina de estados | `quak/camera/state.py` |
| GUI | tkinter animado | `quak/gui/app.py` |

---

## Instalación

```bash
# Con GUI (recomendado)
pipx install "quak-camera[gui]"

# Solo headless
pipx install quak-camera
```

## Uso

```bash
# Simulación completa (sin hardware BT/WiFi real)
quak-gui --sim

# Con BT real (Windows/macOS/Linux + adaptador BT)
quak-gui

# Headless (sin GUI)
quak-sim --sim

# Opciones
quak-gui --sim --name "GoPro 1234" --ssid "GP24500123" --password "password1" --port 8080
```

---

## BLE GATT Profile

El anuncio usa el UUID de servicio oficial de GoPro:

```
Advertising UUID:  0000fea6-0000-1000-8000-00805f9b34fb
```

### Características implementadas

| Característica | UUID (b5f9XXXX-aa8d-11e3-9046-0002a5d5c51b) | Permisos |
|---|---|---|
| CMD_REQ | `0072` | Write |
| CMD_RSP | `0073` | Notify |
| SET_REQ | `0074` | Write |
| SET_RSP | `0075` | Notify |
| QRY_REQ | `0076` | Write |
| QRY_RSP | `0077` | Notify |
| WIFI_SSID | `0002` | Read |
| WIFI_PASSWORD | `0003` | Read |
| WIFI_AP_POWER | `0026` | Write |

### Comandos BLE reconocidos

| Comando | Bytes |
|---|---|
| Shutter ON | `03 01 01 01` |
| Shutter OFF | `03 01 01 00` |
| Wi-Fi AP ON | `03 17 01 01` |
| Wi-Fi AP OFF | `03 17 01 00` |
| Sleep | `01 05` |
| HiLight Tag | `01 18` |
| Locate ON/OFF | `03 16 01 01/00` |

---

## HTTP API (Open GoPro)

Base URL: `http://<IP>:8080`  — en hardware real: `http://10.5.5.9:8080`

| Método | Endpoint | Descripción |
|--------|----------|-------------|
| GET | `/gopro/version` | Info del modelo / firmware |
| GET | `/gopro/camera/state` | Estado completo (status + settings) |
| GET/POST | `/gopro/camera/shutter/start` | Iniciar grabación |
| GET/POST | `/gopro/camera/shutter/stop` | Detener grabación |
| GET | `/gopro/camera/presets/get` | Lista de presets |
| POST | `/gopro/camera/presets/set` | Cargar preset |
| PUT | `/gopro/camera/setting` | Cambiar setting (`{setting, option}`) |
| GET | `/gopro/media/list` | Lista de archivos |
| DELETE | `/gopro/media/delete/file?path=` | Borrar archivo |
| GET | `/gopro/camera/stream/start` | Iniciar preview stream |
| GET | `/gopro/camera/keep_alive` | Keep-alive (la app la llama cada 3 s) |

### Settings ID más usados

| ID | Setting | Valores comunes |
|----|---------|-----------------|
| 2  | Resolution | 1=5.3K, 4=4K, 9=1080p |
| 3  | Frame Rate | 0=240, 1=120, 2=60, 5=30 |
| 121 | Digital Lens | 0=Wide, 2=Narrow, 4=Linear |
| 134 | Recording Mode | 12=Video, 17=Photo |

---

## Modo --sim (sin hardware)

En `--sim` el servidor BLE es software-only:
1. Anuncia en logs (sin radio real)
2. Auto-empareja con un "iPhone simulado" tras 2 s
3. Envía `WIFI_AP_ON` automáticamente
4. Levanta el HTTP server en `0.0.0.0:8080` (accesible desde la LAN)

> **Para conectar con una GoPro real** o ser reconocido por la app iPhone
> se necesita hardware Bluetooth (cualquier adaptador BT 4.0+) y la librería
> `bless` instalada. El Wi-Fi AP real requiere un adaptador Wi-Fi en modo AP
> (Linux: `hostapd`, Windows: Mobile Hotspot, macOS: Internet Sharing).

---

## Desarrollo

```bash
git clone ...
cd quak-camera
pip install -e ".[gui]"
quak-gui --sim
```

## Licencia

MIT
