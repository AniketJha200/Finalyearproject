import socket
import struct
import cv2
import numpy as np
import sounddevice as sd
import threading
import getpass
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
import os

# ===== CONFIG =====
VIDEO_HOST = "0.0.0.0"
VIDEO_PORT = 5003
AUDIO_HOST = "0.0.0.0"
AUDIO_PORT = 5004

# audio settings
SAMPLE_RATE = 44100
CHANNELS = 1
# ===================

aesgcm = None
NONCE = b"0123456789ab"   # must match sender
key_ready = False

def recv_exact(conn, length):
    data = b""
    while len(data) < length:
        chunk = conn.recv(length - len(data))
        if not chunk:
            return None
        data += chunk
    return data

def video_thread(conn):
    """Show blurred video until API key entered."""
    global key_ready, aesgcm
    while True:
        len_bytes = recv_exact(conn, 4)
        if not len_bytes:
            print("[RECEIVER] Video connection closed.")
            break
        (frame_len,) = struct.unpack("!I", len_bytes)
        enc_frame = recv_exact(conn, frame_len)
        if enc_frame is None:
            break

        if not key_ready:
            # Try to decode blurred placeholder from encrypted data length
            # (just to get a picture size)
            dummy = np.random.randint(0, 256, (360, 480, 3), dtype=np.uint8)
            blurred = cv2.GaussianBlur(dummy, (25, 25), 0)
            cv2.putText(blurred, "🔒 ENCRYPTED - ENTER KEY", (30, 50),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 0, 255), 2)
            cv2.imshow("Decrypted Stream", blurred)
            cv2.waitKey(1)
            continue

        # If key is ready, decrypt normally
        try:
            decrypted = aesgcm.decrypt(NONCE, enc_frame, None)
        except Exception:
            # wrong key or corrupted frame
            blank = np.zeros((360, 480, 3), dtype=np.uint8)
            cv2.putText(blank, "❌ DECRYPT FAIL", (60, 180),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 0, 255), 2)
            cv2.imshow("Decrypted Stream", blank)
            cv2.waitKey(1)
            continue

        nparr = np.frombuffer(decrypted, np.uint8)
        frame = cv2.imdecode(nparr, cv2.IMREAD_COLOR)
        if frame is None:
            continue

        cv2.imshow("Decrypted Stream", frame)
        if cv2.waitKey(1) & 0xFF == ord('q'):
            break

    conn.close()
    cv2.destroyAllWindows()

def audio_thread(conn):
    """Play random noise until API key entered."""
    global key_ready, aesgcm
    with sd.OutputStream(samplerate=SAMPLE_RATE,
                         channels=CHANNELS,
                         dtype='float32') as stream:
        print("[RECEIVER] Audio stream ready...")
        while True:
            len_bytes = recv_exact(conn, 4)
            if not len_bytes:
                print("[RECEIVER] Audio connection closed.")
                break
            (pkt_len,) = struct.unpack("!I", len_bytes)
            enc_audio = recv_exact(conn, pkt_len)
            if enc_audio is None:
                break

            if not key_ready:
                # play soft white noise to simulate encrypted sound
                noise = (np.random.rand(2048).astype(np.float32) - 0.5) * 0.1
                stream.write(noise)
                continue

            try:
                decrypted = aesgcm.decrypt(NONCE, enc_audio, None)
            except Exception:
                # wrong key: still play static
                noise = (np.random.rand(2048).astype(np.float32) - 0.5) * 0.1
                stream.write(noise)
                continue

            # play real decrypted audio
            stream.write(np.frombuffer(decrypted, dtype=np.float32))

    conn.close()

def main():
    global key_ready, aesgcm

    # 1️⃣ Listen for video
    vsock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    vsock.bind((VIDEO_HOST, VIDEO_PORT))
    vsock.listen(1)
    print(f"[RECEIVER] Listening for VIDEO on {VIDEO_HOST}:{VIDEO_PORT} ...")
    vconn, _ = vsock.accept()
    print("[RECEIVER] Video client connected.")

    # 2️⃣ Listen for audio
    asock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    asock.bind((AUDIO_HOST, AUDIO_PORT))
    asock.listen(1)
    print(f"[RECEIVER] Listening for AUDIO on {AUDIO_HOST}:{AUDIO_PORT} ...")
    aconn, _ = asock.accept()
    print("[RECEIVER] Audio client connected.")

    # 3️⃣ Start threads
    vt = threading.Thread(target=video_thread, args=(vconn,), daemon=True)
    at = threading.Thread(target=audio_thread, args=(aconn,), daemon=True)
    vt.start()
    at.start()

    # 4️⃣ Ask for API key
    api_key = getpass.getpass("Enter API key to unlock AV stream: ").encode()
    key = api_key.ljust(32, b"0")[:32]
    aesgcm = AESGCM(key)
    key_ready = True
    print("[RECEIVER] ✅ Key accepted, decrypting real audio/video...")

    vt.join()
    at.join()

if __name__ == "__main__":
    main()
