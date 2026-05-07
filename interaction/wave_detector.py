import mediapipe as mp
import cv2
import numpy as np
import time

class LightweightWaveDetector:
    def __init__(self):
        self.mp_hands = mp.solutions.hands
        self.hands = self.mp_hands.Hands(
            static_image_mode=False,
            max_num_hands=6,
            min_detection_confidence=0.5,
            min_tracking_confidence=0.5,
            model_complexity=0
        )

        self.hand_states = {}
        self.next_hand_id = 0

        self.MIN_FINGERS_EXTENDED = 4
        self.COOLDOWN = 10.0
        self.POSITION_THRESHOLD_RATIO = 2.0
        self.MAX_TRACKING_LOSS_FRAMES = 5
        self.EDGE_MARGIN = 0.1

        # 手掌朝上检测参数
        self.UPRIGHT_ANGLE_THRESHOLD = 50   # 手掌偏离垂直方向的最大角度（度）
        self.MIN_UPRIGHT_FRAMES = 1          # 持续几帧才触发

    def detect_wave(self, frame):
        """Returns list of hand IDs that waved this frame."""
        rgb_frame = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        results = self.hands.process(rgb_frame)

        waving_hands = []
        current_time = time.time()

        if not results.multi_hand_landmarks:
            self._increment_lost_and_cleanup(set())
            return waving_hands

        current_hands = []
        for hand_landmarks in results.multi_hand_landmarks:
            landmarks = hand_landmarks.landmark
            current_hands.append({
                'landmarks': landmarks,
                'center': self._get_hand_center(landmarks),
                'hand_size': self._get_hand_size(landmarks),
                'matched_id': None
            })

        # 阶段一：旧手找最近的新手
        used_new = set()
        for hand_id, state in self.hand_states.items():
            best_idx, best_dist = None, float('inf')
            threshold = state['hand_size'] * self.POSITION_THRESHOLD_RATIO
            for i, hand_data in enumerate(current_hands):
                if i in used_new:
                    continue
                dist = np.hypot(
                    hand_data['center'][0] - state['last_position'][0],
                    hand_data['center'][1] - state['last_position'][1]
                )
                if dist < threshold and dist < best_dist:
                    best_dist, best_idx = dist, i
            if best_idx is not None:
                current_hands[best_idx]['matched_id'] = hand_id
                used_new.add(best_idx)

        # 阶段二：未匹配的新手加入表
        for hand_data in current_hands:
            if hand_data['matched_id'] is None:
                new_id = self.next_hand_id
                self.next_hand_id += 1
                self.hand_states[new_id] = {
                    'last_wave_time': 0,
                    'last_position': hand_data['center'],
                    'last_seen': current_time,
                    'hand_size': hand_data['hand_size'],
                    'frames_lost': 0,
                    'upright_frames': 0,   # 连续朝上帧数
                }
                hand_data['matched_id'] = new_id
                print(f"[Track] 新手部 #{new_id}")

        # 更新状态并检测招手
        matched_ids = set()
        for hand_data in current_hands:
            hand_id = hand_data['matched_id']
            matched_ids.add(hand_id)
            state = self.hand_states[hand_id]
            state['last_seen'] = current_time
            state['last_position'] = hand_data['center']
            state['hand_size'] = hand_data['hand_size']
            state['frames_lost'] = 0

            if current_time - state['last_wave_time'] < self.COOLDOWN:
                continue

            cx, cy = hand_data['center']
            m = self.EDGE_MARGIN
            if not (m < cx < 1 - m and m < cy < 1 - m):
                state['upright_frames'] = 0
                continue

            if not self._is_open_hand(hand_data['landmarks']):
                state['upright_frames'] = 0
                continue

            # 判断手掌是否朝上（手指指向上方）
            hand_angle = self._get_hand_angle(hand_data['landmarks'])
            if abs(hand_angle) <= self.UPRIGHT_ANGLE_THRESHOLD:
                state['upright_frames'] += 1
                print(f"[Upright] 手部 #{hand_id} 朝上帧 {state['upright_frames']}/{self.MIN_UPRIGHT_FRAMES}，角度={hand_angle:.1f}°")
                if state['upright_frames'] >= self.MIN_UPRIGHT_FRAMES:
                    print(f"[Wave] 手部 #{hand_id} 检测到招手（手掌朝上）！")
                    state['last_wave_time'] = current_time
                    state['upright_frames'] = 0
                    waving_hands.append(hand_id)
            else:
                state['upright_frames'] = 0

        self._increment_lost_and_cleanup(matched_ids)
        return waving_hands

    def _increment_lost_and_cleanup(self, matched_ids):
        to_delete = []
        for hand_id, state in self.hand_states.items():
            if hand_id not in matched_ids:
                state['frames_lost'] = state.get('frames_lost', 0) + 1
                if state['frames_lost'] > self.MAX_TRACKING_LOSS_FRAMES:
                    to_delete.append(hand_id)
        for hand_id in to_delete:
            print(f"[Track] 手部 #{hand_id} 已消失")
            del self.hand_states[hand_id]

    def _get_hand_center(self, landmarks):
        wrist = landmarks[self.mp_hands.HandLandmark.WRIST]
        middle_mcp = landmarks[self.mp_hands.HandLandmark.MIDDLE_FINGER_MCP]
        return ((wrist.x + middle_mcp.x) / 2, (wrist.y + middle_mcp.y) / 2)

    def _get_hand_size(self, landmarks):
        xs = [lm.x for lm in landmarks]
        ys = [lm.y for lm in landmarks]
        return max(max(xs) - min(xs), max(ys) - min(ys))

    def _get_hand_angle(self, landmarks):
        wrist = landmarks[self.mp_hands.HandLandmark.WRIST]
        middle_mcp = landmarks[self.mp_hands.HandLandmark.MIDDLE_FINGER_MCP]
        dx = middle_mcp.x - wrist.x
        dy = middle_mcp.y - wrist.y
        # 0° = 手指正朝上，正负表示左右倾斜
        return np.degrees(np.arctan2(dx, -dy))

    def _is_open_hand(self, landmarks):
        return self._count_extended_fingers(landmarks) >= self.MIN_FINGERS_EXTENDED

    def _count_extended_fingers(self, landmarks):
        count = 0
        wrist = landmarks[self.mp_hands.HandLandmark.WRIST]
        thumb_tip = landmarks[self.mp_hands.HandLandmark.THUMB_TIP]
        thumb_ip = landmarks[self.mp_hands.HandLandmark.THUMB_IP]
        if np.hypot(thumb_tip.x - wrist.x, thumb_tip.y - wrist.y) > \
           np.hypot(thumb_ip.x - wrist.x, thumb_ip.y - wrist.y) * 1.1:
            count += 1
        tips = [self.mp_hands.HandLandmark.INDEX_FINGER_TIP,
                self.mp_hands.HandLandmark.MIDDLE_FINGER_TIP,
                self.mp_hands.HandLandmark.RING_FINGER_TIP,
                self.mp_hands.HandLandmark.PINKY_TIP]
        pips = [self.mp_hands.HandLandmark.INDEX_FINGER_PIP,
                self.mp_hands.HandLandmark.MIDDLE_FINGER_PIP,
                self.mp_hands.HandLandmark.RING_FINGER_PIP,
                self.mp_hands.HandLandmark.PINKY_PIP]
        for tip, pip in zip(tips, pips):
            if landmarks[tip].y < landmarks[pip].y:
                count += 1
        return count

    def __del__(self):
        if hasattr(self, 'hands'):
            self.hands.close()