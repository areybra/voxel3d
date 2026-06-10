# 🤚 Hand Tracking 3D Voxel Builder

Aplikasi membangun voxel 3D secara real-time menggunakan **gesture tangan** yang ditangkap melalui webcam. Dibangun dengan MediaPipe, OpenGL, dan Pygame.

---

## 📋 Daftar Isi

- [Demo & Fitur](#-fitur-utama)
- [Instalasi](#-instalasi)
- [Cara Menjalankan](#-cara-menjalankan)
- [Kontrol Tangan](#-kontrol-tangan)
- [Kontrol Keyboard](#-kontrol-keyboard-fallback)
- [Struktur Program](#-struktur-program)
- [Troubleshooting](#-troubleshooting)

---

## ✨ Fitur Utama

- **Hand tracking real-time** menggunakan MediaPipe (21 landmark titik tangan)
- **Grid 3D 8×8×8** dengan garis bantu (grid lines) sebagai panduan penempatan voxel
- **6 gesture tangan** untuk kontrol penuh tanpa keyboard
- **Indikator visual pinch** — garis berwarna antara jempol dan telunjuk menunjukkan jarak secara real-time
- **Animasi explode** — semua voxel meledak menjadi partikel 3D dengan efek gravitasi
- **8 pilihan warna** voxel yang bisa diganti dengan gesture
- **Overlay kamera** di sudut kiri bawah layar menampilkan landmark tangan secara live
- **Progress bar** countdown untuk aksi explode (5 detik)

---

## 🛠 Instalasi

### Persyaratan Sistem

| Komponen | Minimum |
|---|---|
| Python | 3.9 – 3.12 (disarankan **3.11**) |
| Webcam | 640×480, 30fps |
| OS | Windows 10+, Ubuntu 20.04+, macOS 12+ |
| RAM | 4 GB |
| GPU | Opsional (OpenGL software rendering cukup) |

### Install Library

```bash
pip install opencv-python==4.13.0.92 \
            mediapipe==0.10.35 \
            numpy \
            PyOpenGL==3.1.10 \
            PyOpenGL-accelerate==3.1.10 \
            pygame==2.6.1
```

#### Windows
```bash
python -m pip install --upgrade pip
pip install opencv-python==4.13.0.92 mediapipe==0.10.35 numpy PyOpenGL==3.1.10 PyOpenGL-accelerate==3.1.10 pygame==2.6.1
```

#### Linux (Ubuntu/Debian)
```bash
sudo apt update && sudo apt install -y python3-dev libgl1 libglib2.0-0 libsm6 libxext6 libxrender-dev
pip install opencv-python==4.13.0.92 mediapipe==0.10.35 numpy PyOpenGL==3.1.10 PyOpenGL-accelerate==3.1.10 pygame==2.6.1
```

#### macOS (termasuk Apple Silicon M1/M2/M3)
```bash
pip install opencv-python==4.13.0.92 mediapipe==0.10.35 numpy PyOpenGL==3.1.10 PyOpenGL-accelerate==3.1.10 pygame==2.6.1
```

### Verifikasi Instalasi

```bash
python -c "
import cv2, mediapipe, numpy, OpenGL, pygame
print('opencv    :', cv2.__version__)
print('mediapipe :', mediapipe.__version__)
print('numpy     :', numpy.__version__)
print('pygame    :', pygame.__version__)
print('Semua library OK!')
"
```

---

## ▶ Cara Menjalankan

```bash
python voxel_builder.py
```

1. Izinkan akses kamera saat diminta
2. Tampilan layar terbagi: **view 3D grid** di tengah, **overlay kamera** di pojok kiri bawah, **panel kontrol** di kanan
3. Arahkan tangan ke depan kamera pada jarak **40–70 cm**
4. Gunakan gesture di bawah untuk membangun

---

## 🤚 Kontrol Tangan

Semua kontrol cukup dengan **1 tangan**.

### ☝ POINT — Gerakkan Cursor
Acungkan **hanya jari telunjuk**, jari lain dilipat.

- Posisi ujung telunjuk dipetakan langsung ke grid XZ
- Geser tangan ke kiri/kanan/atas/bawah untuk memindahkan cursor
- Cursor tampil sebagai wireframe kuning berkedip di grid

```
Tangan: [telunjuk naik] [jari lain turun]
```

---

### ✊ FIST — Rotasi View 3D
**Kepalkan** semua jari rapat.

- Saat kepalan pertama terdeteksi, posisi telapak dijadikan titik anchor
- **Geser kepalan ke kiri/kanan** → rotasi horizontal (yaw)
- **Geser kepalan ke atas/bawah** → rotasi vertikal (pitch)
- Lepaskan kepalan untuk berhenti memutar; saat mengepal lagi, rotasi dilanjut dari posisi terakhir

```
Tangan: [semua jari menggenggam rapat]
```

---

### 🤏 PINCH — Buat Block
Dekatkan ujung **jempol ke ujung telunjuk** hingga hampir menyentuh.

- Threshold jarak pinch: **< 0.08** (normalised)
- **Indikator visual** muncul di frame kamera:
  - Garis antara jempol dan telunjuk — **merah** saat hampir pinch, **hijau** saat jauh
  - Lingkaran di ujung kedua jari membesar saat semakin dekat
  - Label jarak pixel (`42px`) ditampilkan di tengah garis
- Block ditempatkan di posisi cursor saat ini
- Ada cooldown **0.4 detik** agar tidak double-place

```
Tangan: [jempol ↔ telunjuk sangat dekat]
```

---

### 🖕 MIDDLE — Hapus Block
Acungkan **hanya jari tengah**, jari lain dilipat.

- Menghapus voxel di posisi cursor aktif
- Ada cooldown **0.4 detik**

```
Tangan: [jari tengah naik] [telunjuk & jari lain turun]
```

---

### 🖖 THREE — Ganti Warna
Acungkan **telunjuk + jari tengah + jari manis** bersamaan (pinky turun).

- Warna berganti ke warna berikutnya dalam palet (cycle)
- Ada cooldown **0.4 detik**
- Total 8 warna tersedia

| No | Warna | No | Warna |
|---|---|---|---|
| 0 | 🔵 Blue | 4 | 🟣 Purple |
| 1 | 🟢 Green | 5 | 🟠 Orange |
| 2 | 🔴 Red | 6 | 🩵 Cyan |
| 3 | 🟡 Yellow | 7 | 🩷 Pink |

```
Tangan: [telunjuk + tengah + manis naik] [pinky turun]
```

---

### 🖐 OPEN PALM — Explode All (tahan 5 detik)
Buka semua jari selebar mungkin.

- **Progress bar** oranye muncul di bagian bawah layar
- Countdown `EXPLODE in 4.2s` ditampilkan
- Bar berubah merah dan berkedip saat < 1 detik tersisa
- Setelah 5 detik penuh: semua voxel **meledak** menjadi partikel 3D
  - Partikel terbang ke segala arah dengan kecepatan acak
  - Gravitasi menarik partikel ke bawah
  - Partikel memudar dan menghilang dalam 1–2 detik
- Teks **💥 B O O M 💥** muncul di layar

```
Tangan: [semua 4 jari naik lebar] → tahan 5 detik
```

---

## ⌨ Kontrol Keyboard (Fallback)

Keyboard bisa digunakan bersamaan dengan gesture tangan.

| Tombol | Fungsi |
|---|---|
| `W` / `S` | Geser cursor maju / mundur (sumbu Z) |
| `A` / `D` | Geser cursor kiri / kanan (sumbu X) |
| `Q` / `E` | Naik / turun cursor (sumbu Y) |
| `SPACE` | Tempatkan voxel di posisi cursor |
| `X` | Hapus voxel di posisi cursor |
| `C` | Ganti warna (cycle) |
| `R` | Trigger explode langsung |
| `ESC` | Keluar dari aplikasi |

---

## 🏗 Struktur Program

```
voxel_builder.py
│
├── get_gesture(lm)          # Analisis 21 landmark → nama gesture
│
├── CameraThread             # Thread terpisah untuk webcam
│   ├── Baca frame kamera
│   ├── Proses MediaPipe
│   ├── Gambar indikator pinch di frame
│   └── Export: gesture, index_pos, thumb_pos, palm_pos
│
├── Particle                 # Partikel untuk animasi explode
│   ├── update(dt)           # Fisika: gravitasi + gerak
│   └── draw()               # Render kubus kecil dengan fade
│
├── draw_cube()              # Render voxel dengan shading per sisi
├── draw_grid()              # Render grid lantai + tepi vertikal
├── draw_cursor()            # Wireframe kuning berkedip
├── draw_cam_overlay()       # Upload frame kamera ke OpenGL
│
└── main()
    ├── Init Pygame + OpenGL
    ├── Loop utama (60 FPS)
    │   ├── Baca gesture dari CameraThread
    │   ├── Proses logika gesture
    │   ├── Update partikel explode
    │   ├── Render scene 3D (OpenGL)
    │   └── Render HUD 2D (Pygame surface → OpenGL overlay)
    └── Cleanup
```

### Sistem Koordinat Grid

```
     Y (atas)
     │
     │    Z (jauh)
     │   /
     │  /
     │ /
     └──────── X (kanan)

Grid: 8×8×8 unit
Cursor posisi: (0–7, 0–7, 0–7)
```

---

## 🔧 Troubleshooting

**Kamera tidak terdeteksi**
```bash
# Ganti index kamera (0, 1, 2, ...)
# Edit baris di CameraThread.run():
cap = cv2.VideoCapture(1)  # coba index 1
```

**Gesture tidak akurat / sering salah deteksi**
- Pastikan pencahayaan cukup terang dan merata
- Hindari background yang ramai / warna mirip kulit
- Jarak tangan optimal: **40–70 cm** dari kamera
- Naikkan threshold deteksi di `mp_hands.Hands(min_detection_confidence=0.8)`

**Performa lambat / frame rate rendah**
- Kurangi resolusi kamera: ubah `CAM_W, CAM_H = 240, 180`
- Kurangi `FPS = 30`
- Nonaktifkan `PyOpenGL-accelerate` jika ada konflik compile

**Error `ImportError: libGL.so` di Linux**
```bash
sudo apt install libgl1-mesa-glx
```

**Error `pygame.error: No available video device` di server headless**
```bash
export SDL_VIDEODRIVER=dummy
export SDL_AUDIODRIVER=dummy
```

---

## 📦 Versi Library

| Library | Versi |
|---|---|
| opencv-python | 4.13.0.92 |
| mediapipe | 0.10.35 |
| numpy | ≥ 1.24 |
| PyOpenGL | 3.1.10 |
| PyOpenGL-accelerate | 3.1.10 |
| pygame | 2.6.1 |
| Python | 3.9 – 3.12 |

---

## 📄 Lisensi

Proyek ini bebas digunakan untuk keperluan belajar dan pengembangan pribadi.
Library yang digunakan masing-masing mengikuti lisensi aslinya:
MediaPipe (Apache 2.0), OpenCV (Apache 2.0), Pygame (LGPL), PyOpenGL (BSD).
