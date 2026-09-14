"""Interactive stereo camera calibration utility."""

from __future__ import annotations

import argparse
import logging
import time
from pathlib import Path

from ..config import AppConfig


LOGGER = logging.getLogger(__name__)


def build_parser() -> argparse.ArgumentParser:
    defaults = AppConfig.load()
    parser = argparse.ArgumentParser(description="双目摄像头标定")
    parser.add_argument("--columns", type=int, default=9, help="棋盘格内角点列数")
    parser.add_argument("--rows", type=int, default=6, help="棋盘格内角点行数")
    parser.add_argument(
        "--square-mm", type=float, default=25.0, help="单格边长（毫米）"
    )
    parser.add_argument("--samples", type=int, default=15, help="目标采样数量")
    parser.add_argument(
        "--output",
        type=Path,
        default=defaults.paths.calibration,
        help="标定结果输出路径",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s | %(message)s")
    if args.columns < 2 or args.rows < 2 or args.samples < 5 or args.square_mm <= 0:
        raise SystemExit("角点数至少为 2×2、样本至少 5 组、方格尺寸必须大于 0")

    try:
        import cv2
        import numpy as np
        from picamera2 import Picamera2
    except ImportError as exc:
        raise SystemExit(f"标定依赖未安装：{exc}") from exc

    config = AppConfig.load().camera
    board = (args.columns, args.rows)
    left_camera = Picamera2(camera_num=config.left_index)
    right_camera = Picamera2(camera_num=config.right_index)
    started = []

    try:
        for camera in (left_camera, right_camera):
            video = camera.create_video_configuration(
                main={
                    "size": (config.width, config.height),
                    "format": "RGB888",
                }
            )
            camera.configure(video)
            camera.start()
            started.append(camera)
        time.sleep(config.warmup_seconds)

        object_template = np.zeros((board[0] * board[1], 3), np.float32)
        object_template[:, :2] = np.mgrid[0 : board[0], 0 : board[1]].T.reshape(
            -1, 2
        )
        object_template *= args.square_mm
        object_points, image_points_left, image_points_right = [], [], []
        gray_left = gray_right = None

        LOGGER.info("棋盘格 %s；按 C 捕获，Q 提前结束", board)
        cv2.namedWindow("Stereo Calibration", cv2.WINDOW_NORMAL)
        while len(object_points) < args.samples:
            left = left_camera.capture_array()
            right = right_camera.capture_array()
            gray_left = cv2.cvtColor(left, cv2.COLOR_RGB2GRAY)
            gray_right = cv2.cvtColor(right, cv2.COLOR_RGB2GRAY)
            found_left, corners_left = cv2.findChessboardCorners(gray_left, board)
            found_right, corners_right = cv2.findChessboardCorners(gray_right, board)
            display = np.hstack((left, right))

            if found_left and found_right:
                criteria = (
                    cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER,
                    30,
                    0.001,
                )
                corners_left = cv2.cornerSubPix(
                    gray_left, corners_left, (11, 11), (-1, -1), criteria
                )
                corners_right = cv2.cornerSubPix(
                    gray_right, corners_right, (11, 11), (-1, -1), criteria
                )
                cv2.drawChessboardCorners(
                    display[:, : config.width], board, corners_left, True
                )
                cv2.drawChessboardCorners(
                    display[:, config.width :], board, corners_right, True
                )

            cv2.putText(
                display,
                f"{len(object_points)}/{args.samples}",
                (10, 30),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.8,
                (0, 255, 0),
                2,
            )
            cv2.imshow("Stereo Calibration", display)
            key = cv2.waitKey(1) & 0xFF
            if key == ord("c") and found_left and found_right:
                object_points.append(object_template.copy())
                image_points_left.append(corners_left)
                image_points_right.append(corners_right)
                LOGGER.info("已采集 %d/%d", len(object_points), args.samples)
            elif key == ord("q"):
                break

        if len(object_points) < 5 or gray_left is None or gray_right is None:
            LOGGER.error("有效样本不足，至少需要 5 组")
            return 1

        image_size = gray_left.shape[::-1]
        _, matrix_left, distortion_left, _, _ = cv2.calibrateCamera(
            object_points, image_points_left, image_size, None, None
        )
        _, matrix_right, distortion_right, _, _ = cv2.calibrateCamera(
            object_points, image_points_right, image_size, None, None
        )
        criteria = (
            cv2.TERM_CRITERIA_MAX_ITER + cv2.TERM_CRITERIA_EPS,
            200,
            1e-6,
        )
        calibration_result = cv2.stereoCalibrate(
            object_points,
            image_points_left,
            image_points_right,
            matrix_left,
            distortion_left,
            matrix_right,
            distortion_right,
            image_size,
            criteria=criteria,
            flags=cv2.CALIB_FIX_INTRINSIC,
        )
        (
            rms,
            matrix_left,
            distortion_left,
            matrix_right,
            distortion_right,
            rotation,
            translation,
            _,
            _,
        ) = calibration_result
        rect_left, rect_right, proj_left, proj_right, _, _, _ = cv2.stereoRectify(
            matrix_left,
            distortion_left,
            matrix_right,
            distortion_right,
            image_size,
            rotation,
            translation,
            alpha=0,
        )
        map_left_x, map_left_y = cv2.initUndistortRectifyMap(
            matrix_left,
            distortion_left,
            rect_left,
            proj_left,
            image_size,
            cv2.CV_32FC1,
        )
        map_right_x, map_right_y = cv2.initUndistortRectifyMap(
            matrix_right,
            distortion_right,
            rect_right,
            proj_right,
            image_size,
            cv2.CV_32FC1,
        )
        args.output.parent.mkdir(parents=True, exist_ok=True)
        np.savez_compressed(
            args.output,
            K0=matrix_left,
            D0=distortion_left,
            K1=matrix_right,
            D1=distortion_right,
            R=rotation,
            T=translation,
            map0x=map_left_x,
            map0y=map_left_y,
            map1x=map_right_x,
            map1y=map_right_y,
        )
        LOGGER.info("标定完成：RMS=%.4f，基线=%.1fmm", rms, abs(translation[0, 0]))
        LOGGER.info("已保存：%s", args.output)
        return 0
    finally:
        cv2.destroyAllWindows()
        for camera in started:
            try:
                camera.stop()
            except Exception:
                LOGGER.debug("关闭摄像头失败", exc_info=True)


if __name__ == "__main__":
    raise SystemExit(main())
