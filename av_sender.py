import socket
import struct
import cv2
import sounddevice as sd
import threading
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

# ===== CONFIG =====
VIDEO_HOST = "127.0.0.1"
VIDEO_PORT = 5000
AUDIO_HOST = "127.0.0.1"
AUDIO_PORT = 5001

API_KEY = b"my-secret-av-key"   # must match receiver
NONCE = b"0123456789ab"         # 12 bytes, must match receiver (demo only!)
# audio settings
SAMPLE_RATE = 44100
CHANNELS = 1
AUDIO_CHUNK = 2048
# ===================

key = API_KEY.ljust(32, b"0")[:32]
aesgcm = AESGCM(key)

def audio_sender(sock):
    """Capture mic audio, encrypt, and send."""
    def callback(indata, frames, time, status):
        if status:
            print("[SENDER][Audio] Status:", status)
        try:
            # indata = float32 samples (-1.0 to +1.0)
            raw = indata.tobytes()
            enc = aesgcm.encrypt(NONCE, raw, None)
            sock.sendall(struct.pack("!I", len(enc)) + enc)
        except Exception as e:
            print("[SENDER][Audio] Error sending:", e)

    print("[SENDER] Audio streaming started...")
    with sd.InputStream(samplerate=SAMPLE_RATE,
                        channels=CHANNELS,
                        dtype='float32',     # ensure both sides match
                        blocksize=AUDIO_CHUNK,
                        callback=callback):
        try:
            sd.sleep(10**9)  # run indefinitely
        except KeyboardInterrupt:
            print("[SENDER] Audio stream stopped manually.")

def main():
    # video socket connect
    vsock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    vsock.connect((VIDEO_HOST, VIDEO_PORT))
    print("[SENDER] Connected to video receiver.")

    # audio socket connect
    asock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    asock.connect((AUDIO_HOST, AUDIO_PORT))
    print("[SENDER] Connected to audio receiver.")

    # start audio thread
    ath = threading.Thread(target=audio_sender, args=(asock,), daemon=True)
    ath.start()

    cap = cv2.VideoCapture(0)
    if not cap.isOpened():
        print("[SENDER] Cannot open webcam.")
        return

    print("[SENDER] Video streaming started... Press 'q' to stop.")
    while True:
        ret, frame = cap.read()
        if not ret:
            break

        ok, buf = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 80])
        if not ok:
            continue
        data = buf.tobytes()

        try:
            enc_frame = aesgcm.encrypt(NONCE, data, None)
            vsock.sendall(struct.pack("!I", len(enc_frame)) + enc_frame)
        except Exception as e:
            print("[SENDER][Video] Error sending:", e)
            break

        # local preview
        cv2.imshow("Sender preview", frame)
        if cv2.waitKey(1) & 0xFF == ord('q'):
            break

    cap.release()
    vsock.close()
    asock.close()
    cv2.destroyAllWindows()
    print("[SENDER] Stopped cleanly.")

if __name__ == "__main__":
    main()

