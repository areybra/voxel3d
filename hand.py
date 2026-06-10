"""
╔══════════════════════════════════════════════════════════════╗
║          Hand Tracking 3D Voxel Builder  v2.1               ║
╠══════════════════════════════════════════════════════════════╣
║  Instalasi:                                                  ║
║  pip install opencv-python==4.13.0.92 mediapipe==0.10.35    ║
║           numpy PyOpenGL==3.1.10                             ║
║           PyOpenGL-accelerate==3.1.10 pygame==2.6.1         ║
╠══════════════════════════════════════════════════════════════╣
║  KONTROL TANGAN:                                             ║
║  ☝  INDEX  (telunjuk saja)   → Gerakkan cursor di grid XZ   ║
║  ✊ FIST   (kepalan penuh)   → ROTASI view 3D               ║
║  🤏 PINCH  (jempol+telunjuk) → CREATE block                 ║
║        (indikator garis jarak pinch di kamera)               ║
║  🖕 MIDDLE (jari tengah saja) → DELETE block di cursor      ║
║  🖖 THREE  fingers            → GANTI WARNA (cycle)         ║
║  🖐  OPEN PALM 5 detik        → EXPLODE ALL (animasi)        ║
╠══════════════════════════════════════════════════════════════╣
║  KEYBOARD (fallback):                                        ║
║  WASD = gerak cursor  |  Q/E = naik/turun                   ║
║  SPACE = place  |  X = delete  |  C = ganti warna           ║
║  R = explode  |  ESC = keluar                               ║
╚══════════════════════════════════════════════════════════════╝
"""

import cv2
import mediapipe as mp
import numpy as np
import pygame
from pygame.locals import *
from OpenGL.GL import *
from OpenGL.GLU import *
import math, sys, threading, time, random

# ══════════════════════════════════════════════════════════════
#  KONFIGURASI GLOBAL
# ══════════════════════════════════════════════════════════════
WINDOW_W, WINDOW_H  = 1280, 720
CAM_W,    CAM_H     = 320,  240
GRID_SIZE           = 8
VOXEL_SIZE          = 1.0
FPS                 = 60
OPEN_EXPLODE_TIME   = 5.0     # detik tangan terbuka → explode
GESTURE_COOLDOWN    = 0.40    # detik jeda antar aksi

COLOR_PALETTE = [
    (0.20, 0.60, 1.00),  # 0 Blue
    (0.20, 0.85, 0.40),  # 1 Green
    (1.00, 0.35, 0.35),  # 2 Red
    (1.00, 0.85, 0.20),  # 3 Yellow
    (0.80, 0.40, 1.00),  # 4 Purple
    (1.00, 0.60, 0.20),  # 5 Orange
    (0.20, 0.95, 0.95),  # 6 Cyan
    (1.00, 0.60, 0.75),  # 7 Pink
]
COLOR_NAMES = ["Blue","Green","Red","Yellow","Purple","Orange","Cyan","Pink"]

# ══════════════════════════════════════════════════════════════
#  MEDIAPIPE
# ══════════════════════════════════════════════════════════════
mp_hands = mp.solutions.hands
mp_draw  = mp.solutions.drawing_utils
mp_style = mp.solutions.drawing_styles

# ══════════════════════════════════════════════════════════════
#  GESTURE DETECTION
# ══════════════════════════════════════════════════════════════
def _up(lm, tip, pip_):
    return lm[tip].y < lm[pip_].y

def get_gesture(lm):
    """
    Kontrol:
      POINT  – hanya telunjuk naik               → gerakkan cursor (XZ)
      FIST   – semua jari menggenggam / tertutup  → ROTASI view 3D
      PINCH  – jempol dekat telunjuk             → create block
      MIDDLE – hanya jari tengah naik            → delete block
      THREE  – telunjuk+tengah+manis naik        → change color
      OPEN   – semua 4 jari naik (5s)            → explode all
    """
    thumb = lm[4]
    index = lm[8]

    idx_up  = _up(lm, 8,  6)
    mid_up  = _up(lm, 12, 10)
    rng_up  = _up(lm, 16, 14)
    pnk_up  = _up(lm, 20, 18)

    # Jarak pinch jempol ↔ telunjuk (normalised)
    dx = thumb.x - index.x
    dy = thumb.y - index.y
    pinch_dist = math.sqrt(dx*dx + dy*dy)

    # --- prioritas dari yang paling spesifik ---

    # OPEN PALM: semua 4 jari naik
    if idx_up and mid_up and rng_up and pnk_up:
        return "OPEN", pinch_dist

    # THREE: telunjuk+tengah+manis naik, pinky turun
    if idx_up and mid_up and rng_up and not pnk_up:
        return "THREE", pinch_dist

    # PINCH: jempol sangat dekat telunjuk
    if pinch_dist < 0.08:
        return "PINCH", pinch_dist

    # MIDDLE: hanya jari tengah naik
    if mid_up and not idx_up and not rng_up and not pnk_up:
        return "MIDDLE", pinch_dist

    # POINT: hanya telunjuk naik → cursor move
    if idx_up and not mid_up and not rng_up and not pnk_up:
        return "POINT", pinch_dist

    # FIST: semua jari turun / menggenggam → rotasi
    if not idx_up and not mid_up and not rng_up and not pnk_up:
        return "FIST", pinch_dist

    return "NONE", pinch_dist

# ══════════════════════════════════════════════════════════════
#  CAMERA THREAD
# ══════════════════════════════════════════════════════════════
class CameraThread(threading.Thread):
    def __init__(self):
        super().__init__(daemon=True)
        self.frame       = None
        self.gesture     = "NONE"
        self.pinch_dist  = 1.0          # 0..1 jarak pinch
        self.index_pos   = (0.5, 0.5)   # ujung telunjuk norm
        self.thumb_pos   = (0.5, 0.5)   # ujung jempol norm
        self.palm_pos    = (0.5, 0.5)   # pusat telapak norm
        self.running     = True
        self.lock        = threading.Lock()

    def run(self):
        cap = cv2.VideoCapture(0)
        cap.set(cv2.CAP_PROP_FRAME_WIDTH,  CAM_W)
        cap.set(cv2.CAP_PROP_FRAME_HEIGHT, CAM_H)

        with mp_hands.Hands(
            max_num_hands=1,
            min_detection_confidence=0.72,
            min_tracking_confidence=0.65,
        ) as hands:
            while self.running:
                ret, frame = cap.read()
                if not ret:
                    time.sleep(0.01)
                    continue
                frame = cv2.flip(frame, 1)
                rgb   = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
                res   = hands.process(rgb)

                gesture    = "NONE"
                pinch_dist = 1.0
                idx_pos    = (0.5, 0.5)
                thm_pos    = (0.5, 0.5)

                if res.multi_hand_landmarks:
                    hlm = res.multi_hand_landmarks[0]
                    mp_draw.draw_landmarks(
                        frame, hlm,
                        mp_hands.HAND_CONNECTIONS,
                        mp_style.get_default_hand_landmarks_style(),
                        mp_style.get_default_hand_connections_style(),
                    )
                    lm         = hlm.landmark
                    gesture, pinch_dist = get_gesture(lm)
                    idx_pos    = (lm[8].x,  lm[8].y)
                    thm_pos    = (lm[4].x,  lm[4].y)

                    # ── Indikator pinch pada frame kamera ─────────
                    h, w = frame.shape[:2]
                    ix = int(lm[8].x * w); iy = int(lm[8].y * h)
                    tx = int(lm[4].x * w); ty = int(lm[4].y * h)

                    # Garis jarak jempol-telunjuk (warna berubah sesuai jarak)
                    ratio   = max(0.0, min(1.0, pinch_dist / 0.12))
                    r_ch    = int(255 * (1 - ratio))   # merah saat dekat
                    g_ch    = int(255 * ratio)          # hijau saat jauh
                    line_col = (r_ch, g_ch, 50)
                    lw      = max(1, int(3 * (1 - ratio) + 1))
                    cv2.line(frame, (tx, ty), (ix, iy), line_col, lw)

                    # Lingkaran di ujung jempol & telunjuk
                    rad_t = max(3, int(12 * (1 - ratio)))
                    cv2.circle(frame, (tx, ty), rad_t, line_col, -1)
                    cv2.circle(frame, (ix, iy), rad_t, line_col, -1)

                    # Label jarak (pixel)
                    dist_px = int(math.sqrt((ix-tx)**2+(iy-ty)**2))
                    mx, my  = (ix+tx)//2, (iy+ty)//2
                    cv2.putText(frame, f"{dist_px}px", (mx+4, my-4),
                                cv2.FONT_HERSHEY_SIMPLEX, 0.45, line_col, 1)

                    # Label gesture
                    GESTURE_LABELS = {
                        "POINT" : "MOVE CURSOR",
                        "FIST"  : "ROTATE VIEW",
                        "PINCH" : "CREATE",
                        "MIDDLE": "DELETE",
                        "THREE" : "CHANGE COLOR",
                        "OPEN"  : "EXPLODE (hold 5s)",
                        "NONE"  : "...",
                    }
                    cv2.putText(frame, GESTURE_LABELS.get(gesture, gesture),
                                (6, 22), cv2.FONT_HERSHEY_SIMPLEX, 0.65, (60,255,140), 2)

                with self.lock:
                    self.frame      = frame.copy()
                    self.gesture    = gesture
                    self.pinch_dist = pinch_dist
                    self.index_pos  = idx_pos
                    self.thumb_pos  = thm_pos
                    # Pusat telapak (rata-rata MCP joints) untuk tracking FIST
                    self.palm_pos   = (
                        (lm[0].x + lm[5].x + lm[9].x + lm[13].x + lm[17].x) / 5,
                        (lm[0].y + lm[5].y + lm[9].y + lm[13].y + lm[17].y) / 5,
                    ) if res.multi_hand_landmarks else (0.5, 0.5)

        cap.release()

# ══════════════════════════════════════════════════════════════
#  PARTIKEL EXPLODE
# ══════════════════════════════════════════════════════════════
class Particle:
    def __init__(self, x, y, z, color):
        self.x, self.y, self.z = x, y, z
        self.color = color
        speed  = random.uniform(2.5, 7.0)
        theta  = random.uniform(0, math.tau)
        phi    = random.uniform(0, math.pi)
        self.vx = speed * math.sin(phi) * math.cos(theta)
        self.vy = speed * math.cos(phi) + random.uniform(1, 3)
        self.vz = speed * math.sin(phi) * math.sin(theta)
        self.life    = random.uniform(1.0, 2.2)
        self.max_life = self.life
        self.size    = random.uniform(0.08, 0.22)

    def update(self, dt):
        self.vy  -= 9.8 * dt          # gravitasi
        self.x   += self.vx * dt
        self.y   += self.vy * dt
        self.z   += self.vz * dt
        self.life -= dt
        return self.life > 0

    def draw(self):
        alpha = max(0.0, self.life / self.max_life)
        s     = self.size * alpha
        glColor4f(*self.color, alpha)
        draw_cube_raw(self.x, self.y, self.z, s)

# ══════════════════════════════════════════════════════════════
#  OPENGL RENDER HELPERS
# ══════════════════════════════════════════════════════════════
def draw_cube_raw(cx, cy, cz, s):
    """Gambar kubus minimal tanpa shading (untuk partikel)."""
    glBegin(GL_QUADS)
    # +Z
    glVertex3f(cx-s,cy-s,cz+s); glVertex3f(cx+s,cy-s,cz+s)
    glVertex3f(cx+s,cy+s,cz+s); glVertex3f(cx-s,cy+s,cz+s)
    # -Z
    glVertex3f(cx-s,cy-s,cz-s); glVertex3f(cx+s,cy-s,cz-s)
    glVertex3f(cx+s,cy+s,cz-s); glVertex3f(cx-s,cy+s,cz-s)
    # +Y
    glVertex3f(cx-s,cy+s,cz-s); glVertex3f(cx+s,cy+s,cz-s)
    glVertex3f(cx+s,cy+s,cz+s); glVertex3f(cx-s,cy+s,cz+s)
    # -Y
    glVertex3f(cx-s,cy-s,cz-s); glVertex3f(cx+s,cy-s,cz-s)
    glVertex3f(cx+s,cy-s,cz+s); glVertex3f(cx-s,cy-s,cz+s)
    # +X
    glVertex3f(cx+s,cy-s,cz-s); glVertex3f(cx+s,cy-s,cz+s)
    glVertex3f(cx+s,cy+s,cz+s); glVertex3f(cx+s,cy+s,cz-s)
    # -X
    glVertex3f(cx-s,cy-s,cz-s); glVertex3f(cx-s,cy-s,cz+s)
    glVertex3f(cx-s,cy+s,cz+s); glVertex3f(cx-s,cy+s,cz-s)
    glEnd()


def draw_cube(x, y, z, color, size=VOXEL_SIZE, wire=False):
    s = size / 2
    verts = [
        (x-s,y-s,z+s),(x+s,y-s,z+s),(x+s,y+s,z+s),(x-s,y+s,z+s),
        (x-s,y-s,z-s),(x+s,y-s,z-s),(x+s,y+s,z-s),(x-s,y+s,z-s),
    ]
    faces   = [(0,1,2,3),(4,5,6,7),(0,1,5,4),(2,3,7,6),(0,3,7,4),(1,2,6,5)]
    normals = [(0,0,1),(0,0,-1),(0,-1,0),(0,1,0),(-1,0,0),(1,0,0)]
    shades  = [0.90, 0.55, 0.70, 1.00, 0.75, 0.80]

    if wire:
        glPolygonMode(GL_FRONT_AND_BACK, GL_LINE)
        glBegin(GL_QUADS)
        for i, face in enumerate(faces):
            glColor4f(*color, 0.55)
            for vi in face:
                glVertex3fv(verts[vi])
        glEnd()
        glPolygonMode(GL_FRONT_AND_BACK, GL_FILL)
    else:
        glPolygonMode(GL_FRONT_AND_BACK, GL_FILL)
        glBegin(GL_QUADS)
        for i, face in enumerate(faces):
            sh = shades[i]
            glColor3f(min(1.0,color[0]*sh), min(1.0,color[1]*sh), min(1.0,color[2]*sh))
            glNormal3fv(normals[i])
            for vi in face:
                glVertex3fv(verts[vi])
        glEnd()


def draw_grid(size=GRID_SIZE):
    half = size / 2
    glColor4f(0.35, 0.75, 0.40, 0.35)
    glLineWidth(1.0)
    glBegin(GL_LINES)
    for i in range(size + 1):
        xi = -half + i
        glVertex3f(xi, 0, -half); glVertex3f(xi, 0,  half)
        glVertex3f(-half, 0, xi); glVertex3f( half, 0, xi)
    glEnd()
    # Tepi vertikal
    glColor4f(0.3, 0.55, 0.3, 0.25)
    glBegin(GL_LINES)
    for cx, cz in [(-half,-half),(-half,half),(half,-half),(half,half)]:
        glVertex3f(cx, 0, cz); glVertex3f(cx, size, cz)
    glEnd()


def draw_cursor(cx, cy, cz, pulse):
    """Cursor wireframe berkedip kuning."""
    t   = time.time()
    alp = 0.35 + 0.45 * abs(math.sin(t * 5))
    s   = (VOXEL_SIZE * 1.06) / 2
    x, y, z = cx + 0.5, cy + 0.5, cz + 0.5
    verts = [
        (x-s,y-s,z+s),(x+s,y-s,z+s),(x+s,y+s,z+s),(x-s,y+s,z+s),
        (x-s,y-s,z-s),(x+s,y-s,z-s),(x+s,y+s,z-s),(x-s,y+s,z-s),
    ]
    faces = [(0,1,2,3),(4,5,6,7),(0,1,5,4),(2,3,7,6),(0,3,7,4),(1,2,6,5)]
    glPolygonMode(GL_FRONT_AND_BACK, GL_LINE)
    glLineWidth(2.0)
    glBegin(GL_QUADS)
    glColor4f(1.0, 0.92, 0.15, alp)
    for face in faces:
        for vi in face:
            glVertex3fv(verts[vi])
    glEnd()
    glPolygonMode(GL_FRONT_AND_BACK, GL_FILL)
    glLineWidth(1.0)


def draw_cam_overlay(cam_frame):
    if cam_frame is None:
        return
    frame_rgb  = cv2.cvtColor(cam_frame, cv2.COLOR_BGR2RGB)
    frame_rgb  = cv2.resize(frame_rgb, (CAM_W, CAM_H))
    frame_rgb  = np.flipud(frame_rgb).astype(np.uint8)

    glMatrixMode(GL_PROJECTION); glPushMatrix(); glLoadIdentity()
    glOrtho(0, WINDOW_W, 0, WINDOW_H, -1, 1)
    glMatrixMode(GL_MODELVIEW); glPushMatrix(); glLoadIdentity()
    glDisable(GL_DEPTH_TEST)
    glRasterPos2i(10, WINDOW_H - CAM_H - 10)
    glDrawPixels(CAM_W, CAM_H, GL_RGB, GL_UNSIGNED_BYTE, frame_rgb)
    glEnable(GL_DEPTH_TEST)
    glMatrixMode(GL_PROJECTION); glPopMatrix()
    glMatrixMode(GL_MODELVIEW);  glPopMatrix()

# ══════════════════════════════════════════════════════════════
#  HUD HELPERS
# ══════════════════════════════════════════════════════════════
def upload_surface(surf):
    data = pygame.image.tostring(surf, "RGBA", True)
    glMatrixMode(GL_PROJECTION); glPushMatrix(); glLoadIdentity()
    glOrtho(0, WINDOW_W, 0, WINDOW_H, -1, 1)
    glMatrixMode(GL_MODELVIEW); glPushMatrix(); glLoadIdentity()
    glDisable(GL_DEPTH_TEST)
    glRasterPos2i(0, 0)
    glDrawPixels(WINDOW_W, WINDOW_H, GL_RGBA, GL_UNSIGNED_BYTE, data)
    glEnable(GL_DEPTH_TEST)
    glMatrixMode(GL_PROJECTION); glPopMatrix()
    glMatrixMode(GL_MODELVIEW);  glPopMatrix()

# ══════════════════════════════════════════════════════════════
#  MAIN
# ══════════════════════════════════════════════════════════════
def main():
    cam = CameraThread()
    cam.start()

    pygame.init(); pygame.font.init()
    screen = pygame.display.set_mode((WINDOW_W, WINDOW_H),
                                     DOUBLEBUF | OPENGL | RESIZABLE)
    pygame.display.set_caption("🤚 Hand Tracking 3D Voxel Builder v2")
    font_lg = pygame.font.SysFont("consolas", 20, bold=True)
    font_sm = pygame.font.SysFont("consolas", 15)
    clock   = pygame.time.Clock()

    glEnable(GL_DEPTH_TEST)
    glEnable(GL_BLEND)
    glBlendFunc(GL_SRC_ALPHA, GL_ONE_MINUS_SRC_ALPHA)
    glClearColor(0.07, 0.07, 0.13, 1.0)
    glMatrixMode(GL_PROJECTION); glLoadIdentity()
    gluPerspective(45, WINDOW_W/WINDOW_H, 0.1, 200)
    glMatrixMode(GL_MODELVIEW)

    # ── State ─────────────────────────────────────────────────
    voxels     = {}          # (gx,gy,gz) → color_index
    cur_x, cur_y, cur_z = 3, 0, 3
    cur_color  = 0
    cam_yaw    = 30.0
    cam_pitch  = -35.0
    cam_dist   = 18.0
    half       = GRID_SIZE / 2.0

    gesture_timer   = 0.0
    open_hold_start = None   # saat tangan terbuka mulai dihitung
    particles       = []     # list Particle aktif
    exploding       = False  # sedang animasi explode

    # Rotasi via FIST (kepalan)
    fist_anchor     = None   # (px, py) palm center saat mulai FIST
    fist_yaw0       = cam_yaw
    fist_pitch0     = cam_pitch

    def clamp():
        nonlocal cur_x, cur_y, cur_z
        cur_x = max(0, min(GRID_SIZE-1, cur_x))
        cur_y = max(0, min(GRID_SIZE-1, cur_y))
        cur_z = max(0, min(GRID_SIZE-1, cur_z))

    def trigger_explode():
        nonlocal particles, exploding
        if not voxels:
            return
        particles = []
        for (gx,gy,gz), ci in voxels.items():
            c = COLOR_PALETTE[ci]
            cx_ = gx + 0.5; cy_ = gy + 0.5; cz_ = gz + 0.5
            # Beberapa partikel per voxel agar terlihat dramatis
            for _ in range(6):
                particles.append(Particle(cx_, cy_, cz_, c))
        voxels.clear()
        exploding = True

    running = True
    while running:
        dt = clock.tick(FPS) / 1000.0
        gesture_timer = max(0.0, gesture_timer - dt)

        # ── Keyboard fallback ──────────────────────────────────
        for event in pygame.event.get():
            if event.type == QUIT:
                running = False
            elif event.type == KEYDOWN:
                if event.key == K_ESCAPE: running = False
                elif event.key == K_w:    cur_z -= 1
                elif event.key == K_s:    cur_z += 1
                elif event.key == K_a:    cur_x -= 1
                elif event.key == K_d:    cur_x += 1
                elif event.key == K_q:    cur_y += 1
                elif event.key == K_e:    cur_y -= 1
                elif event.key == K_SPACE:
                    clamp(); voxels.setdefault((cur_x,cur_y,cur_z), cur_color)
                elif event.key == K_x:
                    clamp(); voxels.pop((cur_x,cur_y,cur_z), None)
                elif event.key == K_c:
                    cur_color = (cur_color+1) % len(COLOR_PALETTE)
                elif event.key == K_r:
                    trigger_explode()
                clamp()

        # ── Baca kamera ────────────────────────────────────────
        with cam.lock:
            frame      = cam.frame
            gesture    = cam.gesture
            pinch_dist = cam.pinch_dist
            ix, iy     = cam.index_pos
            tx, ty     = cam.thumb_pos
            px_p, py_p = cam.palm_pos    # palm center untuk FIST rotate

        # ── Gesture logic ──────────────────────────────────────

        # POINT → hanya gerakkan cursor di grid XZ
        if gesture == "POINT":
            new_cx = int(ix * GRID_SIZE)
            new_cz = int(iy * GRID_SIZE)
            cur_x  = max(0, min(GRID_SIZE-1, new_cx))
            cur_z  = max(0, min(GRID_SIZE-1, new_cz))
            open_hold_start = None

        # FIST → ROTASI kamera (geser kepalan tangan)
        if gesture == "FIST":
            if fist_anchor is None:
                fist_anchor = (px_p, py_p)
                fist_yaw0   = cam_yaw
                fist_pitch0 = cam_pitch
            else:
                cam_yaw   = fist_yaw0   + (px_p - fist_anchor[0]) * 360
                cam_pitch = max(-85, min(-5,
                                fist_pitch0 + (py_p - fist_anchor[1]) * 160))
        else:
            fist_anchor = None   # reset anchor saat bukan FIST

        # PINCH → CREATE block
        if gesture == "PINCH" and gesture_timer == 0 and not exploding:
            clamp()
            voxels[(cur_x, cur_y, cur_z)] = cur_color
            gesture_timer = GESTURE_COOLDOWN

        # MIDDLE → DELETE block
        if gesture == "MIDDLE" and gesture_timer == 0 and not exploding:
            clamp()
            voxels.pop((cur_x, cur_y, cur_z), None)
            gesture_timer = GESTURE_COOLDOWN

        # THREE → CHANGE COLOR
        if gesture == "THREE" and gesture_timer == 0:
            cur_color = (cur_color + 1) % len(COLOR_PALETTE)
            gesture_timer = GESTURE_COOLDOWN

        # OPEN PALM → tahan 5 detik → EXPLODE
        if gesture == "OPEN":
            if open_hold_start is None:
                open_hold_start = time.time()
            elif time.time() - open_hold_start >= OPEN_EXPLODE_TIME:
                trigger_explode()
                open_hold_start = None
        else:
            open_hold_start = None

        # Update partikel
        if exploding:
            particles = [p for p in particles if p.update(dt)]
            if not particles:
                exploding = False

        # ── RENDER 3D ──────────────────────────────────────────
        glClear(GL_COLOR_BUFFER_BIT | GL_DEPTH_BUFFER_BIT)
        glLoadIdentity()

        rad_yaw   = math.radians(cam_yaw)
        rad_pitch = math.radians(cam_pitch)
        ex  = cam_dist * math.cos(rad_pitch) * math.sin(rad_yaw)
        ey  = cam_dist * math.sin(rad_pitch)
        ez  = cam_dist * math.cos(rad_pitch) * math.cos(rad_yaw)
        ctr = (half, half, half)
        gluLookAt(ex+ctr[0], ey+ctr[1], ez+ctr[2],
                  ctr[0], ctr[1], ctr[2], 0, 1, 0)

        draw_grid(GRID_SIZE)

        # Voxels
        for (gx,gy,gz), ci in voxels.items():
            draw_cube(gx+0.5, gy+0.5, gz+0.5, COLOR_PALETTE[ci])

        # Cursor (hanya saat tidak exploding)
        if not exploding:
            clamp()
            draw_cursor(cur_x, cur_y, cur_z, 0)

        # Partikel explode
        if particles:
            for p in particles:
                p.draw()

        # Overlay kamera
        draw_cam_overlay(frame)

        # ── HUD ────────────────────────────────────────────────
        hud = pygame.Surface((WINDOW_W, WINDOW_H), pygame.SRCALPHA)
        hud.fill((0,0,0,0))

        def T(text, x, y, col=(200,255,200), big=False):
            f = font_lg if big else font_sm
            hud.blit(f.render(text, True, col), (x, y))

        # Panel kanan
        px = WINDOW_W - 295
        pygame.draw.rect(hud, (8,8,18,185),   (px, 8, 282, 365), border_radius=8)
        pygame.draw.rect(hud, (40,180,90,90), (px, 8, 282, 365), width=1, border_radius=8)
        T("VOXEL BUILDER v2", px+10, 16, (80,255,140), big=True)
        T("─"*30, px+10, 40, (45,100,60))
        T("GESTURE CONTROLS:", px+10, 54, (160,255,170), big=True)
        T("☝  POINT    Move cursor (XZ)",    px+14, 78)
        T("✊ FIST     Rotate view 3D",      px+14, 97,  (120,200,255))
        T("🤏 PINCH    Create block",         px+14, 116)
        T("🖕 MIDDLE   Delete block",         px+14, 135)
        T("🖖 THREE    Change color",          px+14, 154)
        T("🖐  OPEN 5s  EXPLODE all!",         px+14, 173, (255,160,60))
        T("─"*30, px+10, 192, (45,100,60))
        T("KEYBOARD:", px+10, 205, (160,255,170), big=True)
        T("WASD / QE  – move cursor",  px+14, 227)
        T("SPACE – place  X – delete", px+14, 244)
        T("C – color  R – explode",    px+14, 261)
        T("ESC – quit",                px+14, 278)
        T("─"*30, px+10, 295, (45,100,60))

        # Warna aktif
        cr = tuple(int(v*255) for v in COLOR_PALETTE[cur_color])
        pygame.draw.circle(hud, cr, (px+18, 321), 10)
        T(f"Color: {COLOR_NAMES[cur_color]}", px+34, 313, cr, big=True)

        # Voxel count
        T(f"Voxels: {len(voxels)}", px+10, 339, (150,210,150))
        T(f"Cursor: ({cur_x},{cur_y},{cur_z})", px+10, 357, (150,210,150))

        # Label kamera
        pygame.draw.rect(hud, (8,8,18,160),
                         (8, WINDOW_H-CAM_H-32, CAM_W+4, 22), border_radius=4)
        T("📷 Hand Tracking Camera", 12, WINDOW_H-CAM_H-28, (100,210,110))

        # Gesture aktif (bawah)
        GLABELS = {
            "POINT" : "POINT  – Moving cursor",
            "FIST"  : "FIST   – Rotating view...",
            "PINCH" : "PINCH  – Creating block...",
            "MIDDLE": "MIDDLE – Deleting block...",
            "THREE" : "THREE  – Changing color",
            "OPEN"  : "OPEN PALM – Hold to EXPLODE!",
            "NONE"  : "(no gesture)",
        }
        GCOLS = {
            "POINT" :(120,220,255), "FIST"  :(80,160,255),
            "PINCH" :(80,255,160),  "MIDDLE":(255,90,90),
            "THREE" :(255,210,60),  "OPEN"  :(255,150,40),
            "NONE"  :(120,120,120),
        }
        gc   = GCOLS.get(gesture,(180,180,180))
        glbl = GLABELS.get(gesture, gesture)
        pygame.draw.rect(hud, (0,0,0,130), (8, WINDOW_H-42, 420, 32), border_radius=5)
        hud.blit(font_lg.render(glbl, True, gc), (16, WINDOW_H-38))

        # OPEN PALM timer bar
        if gesture == "OPEN" and open_hold_start is not None:
            elapsed = time.time() - open_hold_start
            ratio   = min(1.0, elapsed / OPEN_EXPLODE_TIME)
            bar_w   = int(420 * ratio)
            # flash saat mendekati penuh
            bar_col = (255, int(180*(1-ratio)+60), 20) if ratio > 0.8 else (255,160,30)
            pygame.draw.rect(hud, (0,0,0,90),   (8, WINDOW_H-50, 420, 8), border_radius=4)
            pygame.draw.rect(hud, bar_col,       (8, WINDOW_H-50, bar_w, 8), border_radius=4)
            secs_left = max(0.0, OPEN_EXPLODE_TIME - elapsed)
            T(f"EXPLODE in {secs_left:.1f}s", 8, WINDOW_H-68, (255,200,60), big=True)

        # EXPLODE flash overlay
        if exploding and particles:
            alpha_fl = int(min(200, len(particles) * 2))
            flash = pygame.Surface((WINDOW_W, WINDOW_H), pygame.SRCALPHA)
            flash.fill((255, 180, 40, alpha_fl // 4))
            hud.blit(flash, (0, 0))
            T("💥  B O O M  💥", WINDOW_W//2 - 120, WINDOW_H//2 - 24,
              (255,240,60), big=True)

        # Indikator pinch pada HUD (lingkaran kecil di pojok kiri bawah kamera)
        if gesture in ("PINCH","POINT","NONE") and frame is not None:
            ratio_p  = max(0.0, min(1.0, pinch_dist / 0.12))
            rr = int(255*(1-ratio_p)); gg = int(200*ratio_p)
            indicator_col = (rr, gg, 30)
            px_cam   = 10 + int(ix * CAM_W)
            py_cam   = WINDOW_H - CAM_H - 10 + int(iy * CAM_H)
            # Garis melingkar radius menunjukkan jarak pinch
            ring_r   = int(8 + 20*(1-ratio_p))
            pygame.draw.circle(hud, indicator_col, (px_cam, py_cam), ring_r, 2)

        upload_surface(hud)
        pygame.display.flip()

    cam.running = False
    pygame.quit()
    sys.exit()


if __name__ == "__main__":
    print("╔══════════════════════════════════════════════╗")
    print("║   Hand Tracking 3D Voxel Builder  v2.1      ║")
    print("╠══════════════════════════════════════════════╣")
    print("║  Install:                                    ║")
    print("║  pip install opencv-python==4.13.0.92       ║")
    print("║          mediapipe==0.10.35 numpy            ║")
    print("║          PyOpenGL==3.1.10                    ║")
    print("║          PyOpenGL-accelerate==3.1.10         ║")
    print("║          pygame==2.6.1                       ║")
    print("╚══════════════════════════════════════════════╝")
    print()
    print("Izinkan akses kamera saat diminta.")
    print("Tekan ESC untuk keluar.\n")
    main()