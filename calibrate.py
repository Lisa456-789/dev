#!/usr/bin/env python3
"""
双目相机标定工具。
棋盘格: 9列×6行内角点 (即10×7方格)，每格 SQUARE_SIZE mm。
"""

import cv2
import numpy as np
import time
import sys
from picamera2 import Picamera2

CHESSBOARD = (9, 6)
SQUARE_SIZE = 25.0       # mm —— 改成你棋盘格每格的实际大小
CALIB_COUNT = 15
FRAME_W, FRAME_H = 640, 480
OUT_FILE = "stereo_calib.npz"


def main():
    cam0 = Picamera2(camera_num=0)
    cam1 = Picamera2(camera_num=1)
    cfg = cam0.create_video_configuration(main={"size": (FRAME_W, FRAME_H), "format": "RGB888"})
    cam0.configure(cfg)
    cam1.configure(cfg)
    cam0.start()
    cam1.start()
    time.sleep(1)

    objp = np.zeros((CHESSBOARD[0] * CHESSBOARD[1], 3), np.float32)
    objp[:, :2] = np.mgrid[0:CHESSBOARD[0], 0:CHESSBOARD[1]].T.reshape(-1, 2)
    objp *= SQUARE_SIZE

    objpoints, img0, img1 = [], [], []

    print(f"棋盘格 {CHESSBOARD}, 需要 {CALIB_COUNT} 对。c=捕获 q=结束")
    cv2.namedWindow("标定", cv2.WINDOW_NORMAL)

    while True:
        left = cam0.capture_array()
        right = cam1.capture_array()
        gray0 = cv2.cvtColor(left, cv2.COLOR_RGB2GRAY)
        gray1 = cv2.cvtColor(right, cv2.COLOR_RGB2GRAY)

        ret0, c0 = cv2.findChessboardCorners(gray0, CHESSBOARD, None)
        ret1, c1 = cv2.findChessboardCorners(gray1, CHESSBOARD, None)

        disp = np.hstack([left, right])
        if ret0 and ret1:
            cr = (cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER, 30, 0.001)
            c0 = cv2.cornerSubPix(gray0, c0, (11, 11), (-1, -1), cr)
            c1 = cv2.cornerSubPix(gray1, c1, (11, 11), (-1, -1), cr)
            cv2.drawChessboardCorners(disp[:, :FRAME_W], CHESSBOARD, c0, ret0)
            cv2.drawChessboardCorners(disp[:, FRAME_W:], CHESSBOARD, c1, ret1)

        cv2.putText(disp, f"{len(objpoints)}/{CALIB_COUNT}", (10, 30),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.8, (0, 255, 0), 2)
        cv2.imshow("标定", disp)
        k = cv2.waitKey(1) & 0xFF
        if k == ord("c") and ret0 and ret1:
            objpoints.append(objp)
            img0.append(c0)
            img1.append(c1)
            print(f"  [{len(objpoints)}/{CALIB_COUNT}]")
        elif k == ord("q"):
            break

    cv2.destroyAllWindows()
    if len(objpoints) < 5:
        print("不够，至少5对。")
        return

    print("标定…")
    _, K0, D0, _, _ = cv2.calibrateCamera(objpoints, img0, gray0.shape[::-1], None, None)
    _, K1, D1, _, _ = cv2.calibrateCamera(objpoints, img1, gray1.shape[::-1], None, None)

    crit = (cv2.TERM_CRITERIA_MAX_ITER + cv2.TERM_CRITERIA_EPS, 200, 1e-6)
    rms, K0, D0, K1, D1, R, T, E, F = cv2.stereoCalibrate(
        objpoints, img0, img1, K0, D0, K1, D1, gray0.shape[::-1],
        criteria=crit, flags=cv2.CALIB_FIX_INTRINSIC)
    print(f"  RMS: {rms:.4f}")

    R0, R1, P0, P1, Q, _, _ = cv2.stereoRectify(
        K0, D0, K1, D1, gray0.shape[::-1], R, T, alpha=0)
    map0x, map0y = cv2.initUndistortRectifyMap(
        K0, D0, R0, P0, gray0.shape[::-1], cv2.CV_32FC1)
    map1x, map1y = cv2.initUndistortRectifyMap(
        K1, D1, R1, P1, gray1.shape[::-1], cv2.CV_32FC1)

    np.savez_compressed(OUT_FILE,
        K0=K0, D0=D0, K1=K1, D1=D1, R=R, T=T,
        map0x=map0x, map0y=map0y, map1x=map1x, map1y=map1y)
    print(f"  保存 → {OUT_FILE}")
    print(f"  基线 = {abs(T[0,0]):.1f} mm")

    cam0.stop()
    cam1.stop()


if __name__ == "__main__":
    main()
