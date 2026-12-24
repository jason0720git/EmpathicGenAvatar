from app.musetalk_runtime import MuseTalkRuntime, PreparedAvatar
import cv2, numpy as np


class Stable(MuseTalkRuntime):
    def prepare_frames(self, key, frames):
        self._load()
        x, y, w = (190, 146, 204) if key == "K06" else (193, 112, 183)
        if key == "H05":
            x, y, w = 112, 53, 112
        ref = cv2.cvtColor(frames[0], 6)
        pts = cv2.goodFeaturesToTrack(
            ref[y : y + w, x : x + w], 60, 0.01, 6
        ) + np.float32([x, y])
        prepared = []
        for frame in frames:
            dst, ok, _ = cv2.calcOpticalFlowPyrLK(
                ref, cv2.cvtColor(frame, 6), pts, None
            )
            assert ok.sum() > 20
            u, v = np.rint(np.median((dst - pts)[ok == 1], axis=0)).astype(int)
            a, b = x + int(u), y + int(v)
            box = (a, b, a + w, b + w + 10)
            crop = cv2.resize(
                frame[b : b + w + 10, a : a + w],
                (256, 256),
                interpolation=cv2.INTER_LANCZOS4,
            )
            latent = self.vae.get_latents_for_unet(crop)
            mask, rect = self.get_image_prepare_material(
                frame, list(box), fp=self.face_parser, mode="jaw"
            )
            prepared.append(PreparedAvatar(frame, box, mask, rect, latent))
        self.avatars = {key: prepared}
