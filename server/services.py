"""核心业务逻辑：水印检测与去除"""

import io
import base64
import numpy as np
import cv2
from PIL import Image

from utils import check_pixel_limit


def inpaint(image, mask, radius=3, use_telea=True):
    """OpenCV inpainting 封装

    - TELEA：沿等值线（边缘）快速行进，保结构、锐利，适合照片保真
    - NS：Navier-Stokes 流体法，偏平滑（保留作可选项）
    """
    mask_8u = mask.astype(np.uint8)

    if np.sum(mask_8u > 0) == 0:
        return image

    flag = cv2.INPAINT_TELEA if use_telea else cv2.INPAINT_NS
    return cv2.inpaint(image, mask_8u, radius, flag)


def refine_mask(mask, dilate=2, open_iter=1):
    """精炼修复掩码，提升保真度

    - 膨胀：覆盖被画笔边缘遗漏的抗锯齿/半透明水印残留，避免"鬼影"
    - 开运算：去除孤立噪点，避免无谓地改动干净像素
    """
    kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3))
    if dilate > 0:
        mask = cv2.dilate(mask, kernel, iterations=dilate)
    if open_iter > 0:
        mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, kernel, iterations=open_iter)
    return mask


def feather_blend(original, result, mask, feather=2):
    """在掩码边界做羽化过渡，消除修复区与原始图之间的硬接缝

    mask 经过膨胀后，边界环内 result 与原图相近，按高斯权重混合即可无缝衔接。
    """
    mask_f = mask.astype(np.float32) / 255.0
    if feather > 0:
        mask_f = cv2.GaussianBlur(mask_f, (0, 0), feather)
    mask_f = np.clip(mask_f, 0, 1)
    m = mask_f[..., None]
    return (original.astype(np.float32) * (1 - m) + result.astype(np.float32) * m).astype(np.uint8)


def _close_rectangles(a, b, gap):
    """判断两个检测框是否重叠，或在指定间距内相邻。"""
    a_right = a['x'] + a['width']
    a_bottom = a['y'] + a['height']
    b_right = b['x'] + b['width']
    b_bottom = b['y'] + b['height']
    return not (
        a_right + gap < b['x'] or
        b_right + gap < a['x'] or
        a_bottom + gap < b['y'] or
        b_bottom + gap < a['y']
    )


def _merge_rectangles(a, b):
    """合并两个邻近检测框，并保留较高置信度。"""
    x = min(a['x'], b['x'])
    y = min(a['y'], b['y'])
    right = max(a['x'] + a['width'], b['x'] + b['width'])
    bottom = max(a['y'] + a['height'], b['y'] + b['height'])
    return {
        'x': x,
        'y': y,
        'width': right - x,
        'height': bottom - y,
        'confidence': max(a['confidence'], b['confidence']),
    }


def detect_watermark_regions(image):
    """基于 OpenCV 经典 CV 的水印区域检测。

    流水线：
    1. 限制检测图最大边长，避免高分图上固定阈值失真。
    2. LAB 亮度通道 CLAHE 均衡 + 双边滤波，增强低对比度半透明水印。
    3. 融合 Sobel 梯度边缘与局部背景残差，覆盖边缘偏弱的水印。
    4. 形态学闭运算连接文字笔画，膨胀后按轮廓提取候选框。
    5. 结合边缘密度、局部对比度、尺寸占比计算置信度，并合并邻近框。
    """
    if image is None or getattr(image, 'size', 0) == 0:
        return []

    orig_h, orig_w = image.shape[:2]
    max_side = 1024
    if max(orig_h, orig_w) > max_side:
        scale = max_side / max(orig_h, orig_w)
        work = cv2.resize(
            image,
            (max(1, round(orig_w * scale)), max(1, round(orig_h * scale))),
            interpolation=cv2.INTER_AREA,
        )
    else:
        scale = 1.0
        work = image

    h, w = work.shape[:2]
    total_area = h * w

    lab = cv2.cvtColor(work, cv2.COLOR_BGR2LAB)
    lightness, _, _ = cv2.split(lab)
    clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))
    lightness_eq = clahe.apply(lightness)
    lightness_filt = cv2.bilateralFilter(lightness_eq, 9, 50, 50)

    background = cv2.GaussianBlur(lightness_filt, (0, 0), sigmaX=3)
    residual = cv2.absdiff(lightness_filt, background)
    _, residual_mask = cv2.threshold(residual, 5, 255, cv2.THRESH_BINARY)

    grad_x = cv2.Sobel(lightness_filt, cv2.CV_32F, 1, 0, ksize=3)
    grad_y = cv2.Sobel(lightness_filt, cv2.CV_32F, 0, 1, ksize=3)
    gradient = cv2.magnitude(grad_x, grad_y)
    edge_mask = (gradient > 8).astype(np.uint8) * 255

    signal_mask = cv2.bitwise_or(edge_mask, residual_mask)
    candidate_mask = signal_mask

    close_kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (5, 3))
    candidate_mask = cv2.morphologyEx(candidate_mask, cv2.MORPH_CLOSE, close_kernel, iterations=1)
    dilate_kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (3, 3))
    candidate_mask = cv2.dilate(candidate_mask, dilate_kernel, iterations=2)

    contours, _ = cv2.findContours(candidate_mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    candidates = []

    for cnt in contours:
        x, y, cw, ch = cv2.boundingRect(cnt)
        area = cw * ch
        area_ratio = area / total_area

        if area_ratio < 0.002 or area_ratio > 0.5:
            continue
        if cw > w * 0.92 or ch > h * 0.92:
            continue

        aspect = cw / max(ch, 1)
        if aspect > 8 or aspect < 0.125:
            continue

        signal_pixels = int(np.count_nonzero(signal_mask[y:y + ch, x:x + cw]))
        density_score = min(signal_pixels / max(area, 1) / 0.35, 1.0)

        pad = max(2, int(min(cw, ch) * 0.25))
        outer_x0 = max(0, x - pad)
        outer_y0 = max(0, y - pad)
        outer_x1 = min(w, x + cw + pad)
        outer_y1 = min(h, y + ch + pad)
        inner_mean = float(lightness_filt[y:y + ch, x:x + cw].mean())
        outer_mean = float(lightness_filt[outer_y0:outer_y1, outer_x0:outer_x1].mean())
        contrast_score = min(abs(inner_mean - outer_mean) / 35.0, 1.0)
        size_score = min(area_ratio / 0.05, 1.0)

        confidence = round(
            (0.45 * density_score + 0.35 * contrast_score + 0.20 * size_score) * 100,
            1,
        )
        if confidence < 35:
            continue

        candidates.append({
            'x': int(x),
            'y': int(y),
            'width': int(cw),
            'height': int(ch),
            'confidence': confidence,
        })

    gap = max(4, int(round(min(h, w) * 0.008)))
    merged = []
    for candidate in sorted(candidates, key=lambda r: -r['confidence']):
        for index, existing in enumerate(merged):
            if _close_rectangles(candidate, existing, gap):
                merged[index] = _merge_rectangles(existing, candidate)
                break
        else:
            merged.append(candidate)

    inv_scale = 1.0 / scale
    regions = []
    for region in merged:
        x = int(round(region['x'] * inv_scale))
        y = int(round(region['y'] * inv_scale))
        cw = int(round(region['width'] * inv_scale))
        ch = int(round(region['height'] * inv_scale))
        regions.append({
            'x': max(0, min(x, orig_w - 1)),
            'y': max(0, min(y, orig_h - 1)),
            'width': max(1, min(cw, orig_w - x)),
            'height': max(1, min(ch, orig_h - y)),
            'confidence': region['confidence'],
        })

    return regions


def remove_background(image, mode='keep', edge_feather=2):
    """一键去背景：grabCut 自动分割 + 边缘羽化

    - 四边像素作为"确定背景"引导 grabCut，无需人工框选即可分离主体
    - 前景掩码闭运算填补内部小洞、开运算去除孤立噪点
    - alpha 高斯羽化得到平滑抠图边缘

    mode='keep'  : 保留主体，背景变透明，输出 BGRA（PNG 含 alpha）
    mode='remove': 删除主体，用周围背景内容修复，输出 BGR 不透明图
    edge_feather : alpha 边缘羽化半径（越大边缘越柔和）
    """
    h, w = image.shape[:2]
    bgd = np.zeros((1, 65), np.float64)
    fgd = np.zeros((1, 65), np.float64)

    # 初始化：内部全部为"可能前景"，四边为"确定背景"
    mask = np.full((h, w), cv2.GC_PR_FGD, np.uint8)
    border = max(2, int(min(h, w) * 0.02))
    mask[:border, :] = cv2.GC_BGD
    mask[-border:, :] = cv2.GC_BGD
    mask[:, :border] = cv2.GC_BGD
    mask[:, -border:] = cv2.GC_BGD

    try:
        cv2.grabCut(image, mask, None, bgd, fgd, 5, cv2.GC_INIT_WITH_MASK)
    except Exception:
        # grabCut 失败（极端尺寸）时退化为"全部保留"
        mask = np.full((h, w), cv2.GC_PR_FGD, np.uint8)

    fg = np.where((mask == cv2.GC_FGD) | (mask == cv2.GC_PR_FGD), 255, 0).astype(np.uint8)

    # 闭运算填洞 + 开运算去噪
    k = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3))
    fg = cv2.morphologyEx(fg, cv2.MORPH_CLOSE, k, iterations=2)
    fg = cv2.morphologyEx(fg, cv2.MORPH_OPEN, k, iterations=1)

    # 边缘羽化（高斯模糊 alpha）
    if edge_feather > 0:
        fg = cv2.GaussianBlur(fg, (0, 0), edge_feather)
    fg = np.clip(fg, 0, 255).astype(np.uint8)

    b, g, r = cv2.split(image)
    rgba = cv2.merge([b, g, r, fg])

    if mode == 'remove':
        # 删除主体：把主体区域（非前景）当作待修复洞，用 TELEA 补回背景内容
        hole = cv2.bitwise_not(fg)
        result = inpaint(image, hole, radius=3, use_telea=True)
        result = feather_blend(image, result, hole, feather=edge_feather)
        return result

    return rgba


def remove_watermark_manual(image, mask_base64):
    """手动去水印：根据用户提供的 mask 去除水印

    保真优化：
    - 掩码膨胀 + 开运算，覆盖抗锯齿/半透明水印边缘，避免残留鬼影
    - 使用 TELEA 修复（沿边缘推进，保结构、锐利）而非 NS（偏糊）
    - 边界羽化混合，消除修复区硬接缝
    """
    if not isinstance(mask_base64, str) or not mask_base64:
        raise ValueError('mask 数据必须是 base64 字符串')
    mask_b64 = mask_base64.split(',', 1)[1] if ',' in mask_base64 else mask_base64
    try:
        mask_data = base64.b64decode(''.join(mask_b64.split()), validate=True)
    except ValueError:
        raise ValueError('mask 数据不是有效的 base64 编码') from None
    try:
        mask_pil = Image.open(io.BytesIO(mask_data))
    except Exception:
        raise ValueError('mask 数据无法解析为图片') from None
    check_pixel_limit(mask_pil.size)
    try:
        mask_pil.load()
    except Exception:
        raise ValueError('mask 数据无法解析为图片') from None
    mask_pil = mask_pil.convert('L')
    mask_pil = mask_pil.resize((image.shape[1], image.shape[0]), Image.BILINEAR)
    mask = np.array(mask_pil)

    _, mask = cv2.threshold(mask, 127, 255, cv2.THRESH_BINARY)

    if np.sum(mask > 0) == 0:
        return image

    mask = refine_mask(mask, dilate=2)
    result = inpaint(image, mask, radius=3, use_telea=True)
    result = feather_blend(image, result, mask, feather=2)
    return result
