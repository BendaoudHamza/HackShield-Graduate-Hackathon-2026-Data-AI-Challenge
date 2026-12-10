"""Helpers for the optional real-photo evaluation."""
import cv2


def blur(img, k: int = 31):
    return cv2.GaussianBlur(img, (k, k), 0)
