import gc
import io
import os
import tempfile
from pathlib import Path
from typing import Literal, Optional, Tuple

import cv2
import numpy as np
import oxipng
import torch
from PIL import Image

from core.caching import get_cache
from core.ml.model_manager import get_model_manager
from utils.exceptions import ImageProcessingError
from utils.logging import log_message

CONSTRICTED_CENTROID_POLE_RATIO = 0.60
DEEP_LOBE_DISTANCE_RATIO = 0.55
DEEP_LOBE_MIN_SECONDARY_RATIO = 0.10
DEEP_LOBE_MIN_AREA = 25


def _resolve_padding_pair(
    padding_pixels: float,
    padding_horizontal_pixels: Optional[float] = None,
    padding_vertical_pixels: Optional[float] = None,
) -> Tuple[float, float]:
    try:
        fallback = max(0.0, float(padding_pixels))
    except (TypeError, ValueError):
        fallback = 0.0
    try:
        padding_x = (
            fallback
            if padding_horizontal_pixels is None
            else max(0.0, float(padding_horizontal_pixels))
        )
    except (TypeError, ValueError):
        padding_x = fallback
    try:
        padding_y = (
            fallback
            if padding_vertical_pixels is None
            else max(0.0, float(padding_vertical_pixels))
        )
    except (TypeError, ValueError):
        padding_y = fallback
    return padding_x, padding_y


def _anisotropic_safe_area_mask(
    cleaned_mask: np.ndarray,
    padding_x: float,
    padding_y: float,
) -> np.ndarray:
    mask_u8 = np.where(cleaned_mask > 0, 255, 0).astype(np.uint8)
    if padding_x <= 0.0 and padding_y <= 0.0:
        return mask_u8

    radius_x = int(np.ceil(max(0.0, padding_x)))
    radius_y = int(np.ceil(max(0.0, padding_y)))
    if radius_x <= 0 and radius_y <= 0:
        return mask_u8

    yy, xx = np.ogrid[-radius_y : radius_y + 1, -radius_x : radius_x + 1]
    if radius_x <= 0:
        kernel_mask = np.abs(yy) <= radius_y
    elif radius_y <= 0:
        kernel_mask = np.abs(xx) <= radius_x
    else:
        kernel_mask = (xx / float(radius_x)) ** 2 + (yy / float(radius_y)) ** 2 <= 1.0
    kernel = np.where(kernel_mask, 255, 0).astype(np.uint8)
    return cv2.erode(mask_u8, kernel, iterations=1)


def has_multiple_deep_lobes(
    distance_map: np.ndarray,
    max_distance: float,
) -> bool:
    """Return whether a mask contains two substantial deep interior regions."""
    if max_distance <= 0:
        return False

    deep_core = np.where(
        distance_map >= max_distance * DEEP_LOBE_DISTANCE_RATIO,
        1,
        0,
    ).astype(np.uint8)
    component_count, _, stats, _ = cv2.connectedComponentsWithStats(
        deep_core,
        connectivity=8,
    )
    component_areas = sorted(
        (
            int(stats[index, cv2.CC_STAT_AREA])
            for index in range(1, component_count)
            if int(stats[index, cv2.CC_STAT_AREA]) >= DEEP_LOBE_MIN_AREA
        ),
        reverse=True,
    )
    if len(component_areas) < 2:
        return False

    return (
        component_areas[1]
        >= component_areas[0] * DEEP_LOBE_MIN_SECONDARY_RATIO
    )


def pil_to_cv2(pil_image):
    """
    Convert PIL Image to OpenCV format (numpy array)

    Args:
        pil_image (PIL.Image): PIL Image object

    Returns:
        numpy.ndarray: OpenCV image in BGR format
    """
    rgb_image = np.array(pil_image)
    if len(rgb_image.shape) == 3:
        if rgb_image.shape[2] == 3:  # RGB
            return cv2.cvtColor(rgb_image, cv2.COLOR_RGB2BGR)
        elif rgb_image.shape[2] == 4:  # RGBA
            return cv2.cvtColor(rgb_image, cv2.COLOR_RGBA2BGRA)
    return rgb_image


def cv2_to_pil(cv2_image):
    """
    Convert OpenCV image to PIL Image

    Args:
        cv2_image (numpy.ndarray): OpenCV image in BGR or BGRA format

    Returns:
        PIL.Image: PIL Image object
    """
    if len(cv2_image.shape) == 3:
        if cv2_image.shape[2] == 3:  # BGR
            rgb_image = cv2.cvtColor(cv2_image, cv2.COLOR_BGR2RGB)
            return Image.fromarray(rgb_image)
        elif cv2_image.shape[2] == 4:  # BGRA
            rgba_image = cv2.cvtColor(cv2_image, cv2.COLOR_BGRA2RGBA)
            return Image.fromarray(rgba_image)
    return Image.fromarray(cv2_image)


def save_image_with_compression(
    image, output_path, jpeg_quality=95, png_compression=2, verbose=False
):
    """
    Save an image with specified compression settings.

    Args:
        image (PIL.Image): Image to save
        output_path (str or Path): Path to save the image
        jpeg_quality (int): JPEG quality (1-100, higher is better quality)
        png_compression (int): PNG compression level (0-6, higher is more compression)
        verbose (bool): Whether to print verbose logging

    Raises:
        ImageProcessingError: If image saving fails
    """
    output_path = (
        Path(output_path) if not isinstance(output_path, Path) else output_path
    )

    extension = output_path.suffix.lower()
    output_format = None
    save_options = {}

    if extension in [".jpg", ".jpeg"]:
        output_format = "JPEG"
        # JPEG doesn't support transparency - composite on white background
        if image.mode in ["RGBA", "LA"]:
            log_message(
                f"Converting {image.mode} to RGB for JPEG output", verbose=verbose
            )
            background = Image.new("RGB", image.size, (255, 255, 255))
            alpha_channel = image.split()[-1] if image.mode in ["RGBA", "LA"] else None
            background.paste(image, mask=alpha_channel)
            image = background
        elif image.mode == "P":  # Handle Palette mode
            log_message("Converting P mode to RGB for JPEG output", verbose=verbose)
            image = image.convert("RGB")
        elif image.mode != "RGB":
            log_message(
                f"Converting {image.mode} mode to RGB for JPEG output", verbose=verbose
            )
            image = image.convert("RGB")
        save_options["quality"] = max(1, min(jpeg_quality, 100))
        log_message(
            f"Saving JPEG image with quality {save_options['quality']} to {output_path}",
            verbose=verbose,
        )

    elif extension == ".png":
        output_format = "PNG"
        oxipng_level = min(6, max(0, int(png_compression)))
        log_message(
            f"Saving PNG image with compression level {oxipng_level} to {output_path}",
            verbose=verbose,
        )

    elif extension == ".webp":
        output_format = "WEBP"
        save_options["lossless"] = True
        log_message(
            f"Saving WEBP image with lossless quality to {output_path}", verbose=verbose
        )

    else:
        log_message(
            f"Warning: Unknown output extension '{extension}'. Saving as PNG.",
            verbose=verbose,
            always_print=True,
        )
        output_format = "PNG"
        output_path = output_path.with_suffix(".png")
        oxipng_level = min(6, max(0, int(png_compression)))
        log_message(
            f"Saving PNG image with compression level {oxipng_level} to {output_path}",
            verbose=verbose,
        )

    try:
        os.makedirs(output_path.parent, exist_ok=True)

        if output_format == "PNG":
            buffer = io.BytesIO()
            image.save(buffer, format="PNG")
            png_data = buffer.getvalue()

            try:
                optimized_data = oxipng.optimize_from_memory(
                    png_data, level=oxipng_level, optimize_alpha=True
                )
                with open(output_path, "wb") as f:
                    f.write(optimized_data)
            except oxipng.PngError as e:
                log_message(
                    f"oxipng optimization failed: {e}. Falling back to Pillow save.",
                    verbose=verbose,
                    always_print=True,
                )
                # Fallback to Pillow if oxipng fails
                image.save(
                    str(output_path),
                    format="PNG",
                    compress_level=max(0, min(png_compression, 6)),
                    optimize=True,
                )
        else:
            # Use Pillow for non-PNG formats
            image.save(str(output_path), format=output_format, **save_options)
        return True
    except Exception as e:
        log_message(f"Error saving image to {output_path}: {e}", always_print=True)
        raise ImageProcessingError(f"Failed to save image to {output_path}") from e


def binary_mask_rect(mask: np.ndarray) -> Tuple[int, int, int, int]:
    """OpenCV's (x, y, width, height) for positive pixels, without coordinate arrays."""
    if mask.dtype == np.bool_:
        mask = mask.view(np.uint8)
    elif mask.dtype != np.uint8:
        mask = (mask > 0).view(np.uint8)
    return cv2.boundingRect(mask)


def measure_mask_layout(
    mask: np.ndarray, padding_x: float, padding_y: float, *,
    mode: Literal["render", "dimensions", "recenter"] = "render",
    verbose: bool = False,
) -> Optional[Tuple[Tuple[int, int, int, int], Tuple[float, float], bool, Optional[np.ndarray]]]:
    """Return page box, center, pole shift and optional full-page safe mask."""
    x, y, w, h = binary_mask_rect(mask)
    if not w:
        return None
    height, width = mask.shape
    # Keep a real zero on each interior edge for ray casting and erosion.
    # Pipeline probes at zero padding historically include the entire page.
    if (mode != "render" and padding_x == 0) or mask.dtype not in (np.uint8, np.bool_):
        left = top = 0
        right, bottom = width, height
    else:
        left, top = max(0, x - 1), max(0, y - 1)
        right, bottom = min(width, x + w + 1), min(height, y + h + 1)
    crop = mask[top:bottom, left:right]
    padded = np.zeros((crop.shape[0] + 2, crop.shape[1] + 2), np.uint8)
    padded[1:-1, 1:-1] = crop
    distance = cv2.distanceTransform(padded, cv2.DIST_L2, cv2.DIST_MASK_PRECISE)[1:-1, 1:-1]
    if mode == "render" and padding_x == padding_y == 0:
        safe = (crop > 0).astype(np.uint8) * 255
    elif abs(padding_x - padding_y) <= 1e-6:
        safe = (distance >= padding_x).astype(np.uint8) * 255
    else:
        safe = _anisotropic_safe_area_mask(crop, padding_x, padding_y)

    moments = cv2.moments(safe)
    area = moments["m00"]
    if not area:
        return None
    center_x = (moments["m10"] + left * area) / area
    center_y = (moments["m01"] + top * area) / area
    cx, cy = round(center_x) - left, round(center_y) - top
    _, peak, _, pole = cv2.minMaxLoc(distance)
    # The recentering probe also moves single-lobe anchors. Normal layout only
    # moves an anchor when the bubble has multiple substantial lobes.
    threshold = 0.70 if mode == "recenter" else CONSTRICTED_CENTROID_POLE_RATIO
    moved = distance[cy, cx] < peak * threshold and (
        mode == "recenter" or has_multiple_deep_lobes(distance, peak)
    )
    if moved:
        # OpenCV can round equal maxima differently at a different row stride.
        # Keep the full-page tie break only when the anchor depends on it.
        tolerance = 2 * np.spacing(np.float32(peak))
        if crop.shape != mask.shape and np.count_nonzero(distance >= peak - tolerance) > 1:
            full = np.zeros((height + 2, width + 2), np.uint8)
            full[1:-1, 1:-1] = mask
            full_distance = cv2.distanceTransform(full, cv2.DIST_L2, cv2.DIST_MASK_PRECISE)
            px, py = cv2.minMaxLoc(full_distance[1:-1, 1:-1])[3]
            pole = (px - left, py - top)
        log_message(
            f"Centroid in constricted region (dist={distance[cy, cx]:.1f} vs max={peak:.1f}). "
            "Moving anchor to pole of inaccessibility.", verbose=verbose,
        )
        cx, cy = pole
        center_x, center_y = float(cx + left), float(cy + top)
    if not safe[cy, cx]:
        ys, xs = np.nonzero(safe)
        distances = np.sqrt((ys + top - center_y) ** 2 + (xs + left - center_x) ** 2)
        nearest = np.argmin(distances)
        cx, cy = int(xs[nearest]), int(ys[nearest])
        center_x, center_y = float(cx + left), float(cy + top)

    def span(line, anchor):
        before = np.flatnonzero(line[:anchor] == 0)
        after = np.flatnonzero(line[anchor:] == 0)
        radius = min(
            anchor - (int(before[-1]) if before.size else 0),
            int(after[0]) if after.size else len(line) - anchor,
        )
        return 2 * (radius - 1 if radius > 1 else radius)

    safe_w, safe_h = span(safe[cy], cx), span(safe[:, cx], cy)
    if not safe_w or not safe_h:
        return None
    box = (round(center_x - safe_w / 2), round(center_y - safe_h / 2), safe_w, safe_h)
    full_mask = None
    if mode == "recenter":
        full_mask = np.zeros(mask.shape, dtype=bool)
        full_mask[top:bottom, left:right] = safe
    return box, (center_x, center_y), bool(moved), full_mask


def calculate_centroid_expansion_box(
    cleaned_mask: np.ndarray,
    padding_pixels: float = 5.0,
    padding_horizontal_pixels: Optional[float] = None,
    padding_vertical_pixels: Optional[float] = None,
    verbose: bool = False,
    return_constricted: bool = False,
):
    """
    Calculates a guaranteed safe rendering box within a speech bubble to ensure text
    never touches the boundaries. It uses distance transforms to establish a safe zone
    and ray-casts from the center of mass to determine the maximum symmetrical bounds.

    Args:
        cleaned_mask: Binary mask (0/255) of the cleaned speech bubble where 255 represents
                     the bubble interior and 0 represents the background
        padding_pixels: Minimum distance in pixels that text must maintain from bubble edges.
                       Higher values create more padding but smaller text areas.
        verbose: Whether to print detailed processing information for debugging

    Returns:
        Tuple containing:
        - Tuple[int, int, int, int]: Safe box coordinates as [x, y, width, height] where
          (x, y) is the top-left corner.
        - Tuple[float, float]: True geometric center (centroid) of the safe area as (cx, cy).

    Raises:
        ImageProcessingError: If mask is invalid or calculation fails

    Example:
        >>> mask = np.zeros((100, 100), dtype=np.uint8)
        >>> cv2.ellipse(mask, (50, 50), (40, 30), 0, 0, 360, 255, -1)
        >>> box, centroid = calculate_centroid_expansion_box(mask, padding_pixels=10.0)
        >>> log_message(f"Safe box: {box}, Centroid: {centroid}", verbose=True)
        Safe box: (20, 30, 60, 40), Centroid: (50.0, 50.0)
    """
    if cleaned_mask is None:
        raise ImageProcessingError("Invalid or empty mask provided")

    try:
        padding_x, padding_y = _resolve_padding_pair(
            padding_pixels, padding_horizontal_pixels, padding_vertical_pixels,
        )
        layout = measure_mask_layout(cleaned_mask, padding_x, padding_y, verbose=verbose)
        if layout is None:
            raise ImageProcessingError("Failed to create safe area mask")
        guaranteed_box, centroid, moved_to_pole, _ = layout
        box_x, box_y, max_safe_width, max_safe_height = guaranteed_box
        centroid_x, centroid_y = centroid
        mask_h, mask_w = cleaned_mask.shape

        if (
            box_x >= 0
            and box_y >= 0
            and box_x + max_safe_width <= mask_w
            and box_y + max_safe_height <= mask_h
        ):
            log_message(
                f"Safe area: {max_safe_width:.0f}x{max_safe_height:.0f} at ({centroid_x:.0f}, {centroid_y:.0f})",
                verbose=verbose,
            )
            if return_constricted:
                return guaranteed_box, centroid, moved_to_pole
            return guaranteed_box, centroid
        else:
            log_message(
                f"Safe area validation failed: exceeds bounds {mask_w}x{mask_h}",
                verbose=verbose,
                always_print=True,
            )
            raise ImageProcessingError("Failed to create safe area mask")

    except (cv2.error, ValueError, IndexError, ZeroDivisionError, OverflowError) as e:
        log_message(
            f"Safe area calculation error: {e}", verbose=verbose, always_print=True
        )
    except Exception as e:
        log_message(
            f"Safe area calculation failed: {e}", verbose=verbose, always_print=True
        )

    raise ImageProcessingError("Safe area calculation failed")


def image_to_tensor(image: Image.Image, device: torch.device) -> torch.Tensor:
    """Converts a PIL Image to a PyTorch tensor."""
    if image.mode != "RGB":
        image = image.convert("RGB")
    img_np = np.array(image).astype(np.float32) / 255.0
    if img_np.ndim == 2:  # Grayscale to RGB
        img_np = np.stack((img_np,) * 3, axis=-1)
    return torch.from_numpy(img_np).permute(2, 0, 1).unsqueeze(0).to(device)


def tensor_to_image(tensor: torch.Tensor) -> Image.Image:
    """Converts a PyTorch tensor to a PIL Image."""
    img_np = (
        tensor.squeeze(0).permute(1, 2, 0).clamp(0, 1).cpu().numpy() * 255
    ).astype(np.uint8)
    return Image.fromarray(img_np)


def _upscale_image(model, image: Image.Image, device: torch.device) -> Image.Image:
    """Upscales a PIL image using the provided model."""
    tensor_in = image_to_tensor(image, device)
    with torch.no_grad():
        tensor_out = model(tensor_in)
    return tensor_to_image(tensor_out)


def upscale_image_to_dimension(
    model,
    image: Image.Image,
    target: int,
    device: torch.device,
    mode: str,
    model_type: str = "model",
    verbose: bool = False,
) -> Image.Image:
    """
    Upscale until a dimensional target is reached.

    Args:
        mode: 'max' ensures max(width, height) >= target, 'min' ensures min(width, height) >= target
        model_type: Model type identifier ("model" or "model_lite")
    """
    if mode not in {"max", "min"}:
        raise ImageProcessingError("mode must be 'max' or 'min'")

    # Validate input image dimensions
    if image.width <= 0 or image.height <= 0:
        log_message(
            f"Invalid image dimensions: {image.width}x{image.height}. Cannot upscale 0x0 images.",
            always_print=True,
        )
        raise ImageProcessingError(
            f"Invalid image dimensions: {image.width}x{image.height}. Cannot upscale 0x0 images."
        )

    cache = get_cache()
    cache_key = cache.get_upscale_dimension_cache_key(image, target, mode, model_type)
    cached_result = cache.get_upscaled_image(cache_key)
    if cached_result is not None:
        log_message("  - Using cached upscaled image", verbose=verbose)
        return cached_result

    current_image = image

    def met(w: int, h: int) -> bool:
        return (max(w, h) >= target) if mode == "max" else (min(w, h) >= target)

    if met(current_image.width, current_image.height):
        cache.set_upscaled_image(cache_key, current_image, verbose)
        return current_image

    log_message(
        f"Upscaling from {current_image.width}x{current_image.height}...",
        verbose=verbose,
    )
    current_image = _upscale_image(model, current_image, device)
    log_message(f"...to {current_image.width}x{current_image.height}", verbose=verbose)

    # Save intermediate image to disk if more passes will be needed
    if not met(current_image.width, current_image.height):
        temp_file = None
        try:
            temp_fd, temp_file = tempfile.mkstemp(suffix=".png")
            os.close(temp_fd)
            current_image.save(temp_file, format="PNG")

            with Image.open(temp_file) as img_tmp:
                img_tmp.load()
                new_image = img_tmp.copy()

            del current_image
            gc.collect()
            current_image = new_image
            log_message(
                "Saved and reloaded intermediate image before additional passes",
                verbose=verbose,
            )
        except Exception as e:
            log_message(
                f"Warning: Failed to save intermediate image to disk: {e}. Continuing with in-memory processing.",
                verbose=verbose,
            )
        finally:
            if temp_file and os.path.exists(temp_file):
                try:
                    os.remove(temp_file)
                except Exception:
                    pass

    while not met(current_image.width, current_image.height):
        log_message(
            f"Upscaling from {current_image.width}x{current_image.height} (additional pass)...",
            verbose=verbose,
        )
        current_image = _upscale_image(model, current_image, device)
        log_message(
            f"...to {current_image.width}x{current_image.height}", verbose=verbose
        )

        # Save intermediate image to disk to free memory
        temp_file = None
        try:
            temp_fd, temp_file = tempfile.mkstemp(suffix=".png")
            os.close(temp_fd)
            current_image.save(temp_file, format="PNG")
            del current_image
            gc.collect()

            with Image.open(temp_file) as img_tmp:
                img_tmp.load()
                current_image = img_tmp.copy()

            log_message(
                "Saved and reloaded intermediate image to free memory",
                verbose=verbose,
            )
        except Exception as e:
            log_message(
                f"Warning: Failed to save intermediate image to disk: {e}. Continuing with in-memory processing.",
                verbose=verbose,
            )
        finally:
            if temp_file and os.path.exists(temp_file):
                try:
                    os.remove(temp_file)
                except Exception:
                    pass  # Ignore errors during cleanup

    cache.set_upscaled_image(cache_key, current_image, verbose)
    return current_image


def upscale_image(
    image: Image.Image, factor: float, model_type: str = "model", verbose: bool = False
) -> Image.Image:
    """Upscales an image by a given factor.

    Args:
        image: Image to upscale
        factor: Upscaling factor
        model_type: Model type to use - "model" or "model_lite"
        verbose: Whether to print verbose logging
    """
    if factor == 1.0:
        return image

    cache = get_cache()
    cache_key = cache.get_upscale_cache_key(image, factor, model_type)
    cached_upscale = cache.get_upscaled_image(cache_key)
    if cached_upscale is not None:
        log_message("  - Using cached upscaled image", verbose=verbose)
        return cached_upscale

    model_manager = get_model_manager()
    if model_type == "model_lite":
        upscale_model = model_manager.load_upscale_lite()
        log_message(f"Upscaling image by {factor}x with lite model...", verbose=verbose)
    else:
        upscale_model = model_manager.load_upscale()
        log_message(f"Upscaling image by {factor}x...", verbose=verbose)
    device = model_manager.device

    target_width = int(image.width * factor)
    target_height = int(image.height * factor)

    upscaled_image = upscale_image_to_dimension(
        upscale_model,
        image,
        max(target_width, target_height),
        device,
        "max",
        model_type,
        verbose,
    )
    result = upscaled_image.resize((target_width, target_height), Image.LANCZOS)

    cache.set_upscaled_image(cache_key, result)
    return result


def resize_to_max_side(
    image: Image.Image, max_side: int, verbose: bool = False
) -> Image.Image:
    """Resize so that the largest side equals max_side (aspect ratio preserved)."""
    width, height = image.size
    current_max = max(width, height)
    if current_max == max_side:
        return image
    scale = max_side / current_max
    new_width = max(1, int(round(width * scale)))
    new_height = max(1, int(round(height * scale)))
    log_message(
        f"Resizing to max-side {max_side}: {width}x{height} -> {new_width}x{new_height}",
        verbose=verbose,
    )
    return image.resize((new_width, new_height), Image.LANCZOS)


def resize_to_min_side(
    image: Image.Image, min_side: int, verbose: bool = False
) -> Image.Image:
    """Resize so that the smallest side equals min_side (aspect ratio preserved)."""
    width, height = image.size

    # Validate input image dimensions
    if width <= 0 or height <= 0:
        log_message(
            f"Invalid image dimensions: {width}x{height}. Cannot resize 0x0 images.",
            always_print=True,
        )
        raise ImageProcessingError(
            f"Invalid image dimensions: {width}x{height}. Cannot resize 0x0 images."
        )

    current_min = min(width, height)
    if current_min == min_side:
        return image
    scale = min_side / current_min
    new_width = max(1, int(round(width * scale)))
    new_height = max(1, int(round(height * scale)))
    log_message(
        f"Resizing to min-side {min_side}: {width}x{height} -> {new_width}x{new_height}",
        verbose=verbose,
    )
    return image.resize((new_width, new_height), Image.LANCZOS)


def convert_image_to_target_mode(
    pil_image: Image.Image, target_mode: str, verbose: bool = False
) -> Image.Image:
    """
    Convert a PIL image to the target color mode (RGB or RGBA).

    Handles complex transparency flattening and mode conversion with multiple
    fallback strategies to ensure robust image processing.

    Args:
        pil_image: The PIL image to convert
        target_mode: Target mode ("RGB" or "RGBA")
        verbose: Whether to print detailed logging

    Returns:
        PIL.Image: The converted image in the target mode
    """
    if pil_image.mode == target_mode:
        return pil_image

    if target_mode == "RGB":
        if (
            pil_image.mode == "RGBA"
            or pil_image.mode == "LA"
            or (pil_image.mode == "P" and "transparency" in pil_image.info)
        ):
            log_message(
                f"Converting {pil_image.mode} to RGB (flattening transparency)",
                verbose=verbose,
            )
            background = Image.new("RGB", pil_image.size, (255, 255, 255))
            try:
                mask = None
                if pil_image.mode == "RGBA":
                    mask = pil_image.split()[3]
                elif pil_image.mode == "LA":
                    mask = pil_image.split()[1]
                elif pil_image.mode == "P" and "transparency" in pil_image.info:
                    temp_rgba = pil_image.convert("RGBA")
                    mask = temp_rgba.split()[3]

                if mask:
                    background.paste(pil_image, mask=mask)
                    pil_image = background
                else:
                    pil_image = pil_image.convert("RGB")
            except Exception as paste_err:
                log_message(
                    f"Warning: Paste failed, trying alpha_composite: {paste_err}",
                    verbose=verbose,
                )
                try:
                    background_comp = Image.new("RGB", pil_image.size, (255, 255, 255))
                    img_rgba_for_composite = (
                        pil_image
                        if pil_image.mode == "RGBA"
                        else pil_image.convert("RGBA")
                    )
                    pil_image = Image.alpha_composite(
                        background_comp.convert("RGBA"), img_rgba_for_composite
                    ).convert("RGB")
                    log_message(
                        "Alpha composite conversion successful", verbose=verbose
                    )
                except Exception as composite_err:
                    log_message(
                        f"Warning: Alpha composite failed, using simple convert: {composite_err}",
                        verbose=verbose,
                    )
                    pil_image = pil_image.convert("RGB")  # Final fallback conversion
        else:  # Non-transparent conversion to RGB
            log_message(f"Converting {pil_image.mode} to RGB", verbose=verbose)
            pil_image = pil_image.convert("RGB")
    elif target_mode == "RGBA":
        log_message(f"Converting {pil_image.mode} to RGBA", verbose=verbose)
        pil_image = pil_image.convert("RGBA")

    return pil_image


def process_bubble_image_cached(
    bubble_image_pil: Image.Image,
    upscale_model,
    device: torch.device,
    target_min_side: int = 200,
    mode: str = "min",
    model_type: str = "model",
    verbose: bool = False,
) -> Image.Image:
    """
    Process a bubble image with upscaling, using cache for the complete pipeline.

    This function handles the complete bubble processing pipeline:
    1. Upscales the bubble to meet minimum size requirements
    2. Resizes to exact minimum side length
    3. Caches the final result

    Args:
        bubble_image_pil: The bubble image to process
        upscale_model: The upscaling model to use
        device: PyTorch device for model inference
        target_min_side: Target minimum side length
        mode: Upscaling mode ('max' or 'min')
        model_type: Model type identifier ("model" or "model_lite")
        verbose: Whether to print detailed logging

    Returns:
        Image.Image: The processed bubble image
    """
    cache = get_cache()
    cache_key = cache.get_bubble_processing_cache_key(
        bubble_image_pil, target_min_side, mode, model_type
    )
    cached_result = cache.get_upscaled_image(cache_key)
    if cached_result is not None:
        log_message("  - Using cached bubble processing result", verbose=verbose)
        return cached_result

    upscaled_bubble = upscale_image_to_dimension(
        upscale_model,
        bubble_image_pil,
        target_min_side,
        device,
        mode,
        model_type,
        verbose,
    )

    resized_bubble = resize_to_min_side(upscaled_bubble, target_min_side, verbose)

    cache.set_upscaled_image(cache_key, resized_bubble, verbose)
    return resized_bubble
