//! Screenshots: the size the model reads whole, blurred password fields, PNG.

use crate::os::{Rect, Rgb};

/// Patches of 28 × 28 pixels; at most 1568 of them and a long edge of at most 1568
/// (the server's `devices/computer.py` `fit` does the same and checks again).
pub const PATCH: u32 = 28;

/// The largest size of this shape within `max_edge` and `max_patches`, never enlarged.
pub fn fit(width: u32, height: u32, max_edge: u32, max_patches: u32) -> (u32, u32) {
    let fits = |w: u32, h: u32| {
        let across = w.div_ceil(PATCH);
        let down = h.div_ceil(PATCH);
        across * PATCH <= max_edge && down * PATCH <= max_edge && across * down <= max_patches
    };
    let (width, height) = (width.max(1), height.max(1));
    if fits(width, height) {
        return (width, height);
    }
    let shape = |w: u32| ((height as f64 * w as f64 / width as f64).round() as u32).max(1);
    let (mut low, mut high) = (1u32, width);
    while low < high {
        let middle = (low + high).div_ceil(2);
        if fits(middle, shape(middle)) {
            low = middle;
        } else {
            high = middle - 1;
        }
    }
    (low, shape(low))
}

/// Shrink by averaging the source pixels each target pixel covers.
pub fn shrink(image: &Rgb, width: u32, height: u32) -> Rgb {
    if (width, height) == (image.width, image.height) || width == 0 || height == 0 {
        return image.clone();
    }
    let mut pixels = Vec::with_capacity((width * height * 3) as usize);
    for ty in 0..height {
        let y0 = (ty as u64 * image.height as u64 / height as u64) as u32;
        let y1 = (((ty + 1) as u64 * image.height as u64).div_ceil(height as u64) as u32).clamp(y0 + 1, image.height);
        for tx in 0..width {
            let x0 = (tx as u64 * image.width as u64 / width as u64) as u32;
            let x1 = (((tx + 1) as u64 * image.width as u64).div_ceil(width as u64) as u32).clamp(x0 + 1, image.width);
            let mut sum = [0u64; 3];
            for y in y0..y1 {
                let row = (y * image.width * 3) as usize;
                for x in x0..x1 {
                    let at = row + (x * 3) as usize;
                    for (c, total) in sum.iter_mut().enumerate() {
                        *total += image.pixels[at + c] as u64;
                    }
                }
            }
            let count = ((y1 - y0) * (x1 - x0)) as u64;
            pixels.extend(sum.iter().map(|total| (total / count) as u8));
        }
    }
    Rgb { width, height, pixels }
}

/// Cover a rectangle with coarse blocks, so what is in it cannot be read.
pub fn blur(image: &mut Rgb, area: Rect) -> bool {
    let x0 = area.x.max(0) as u32;
    let y0 = area.y.max(0) as u32;
    let x1 = ((area.x as i64 + area.width as i64).max(0) as u32).min(image.width);
    let y1 = ((area.y as i64 + area.height as i64).max(0) as u32).min(image.height);
    if x0 >= x1 || y0 >= y1 {
        return false;
    }
    const BLOCK: u32 = 12;
    let mut by = y0;
    while by < y1 {
        let mut bx = x0;
        let ey = (by + BLOCK).min(y1);
        while bx < x1 {
            let ex = (bx + BLOCK).min(x1);
            let mut sum = [0u64; 3];
            for y in by..ey {
                for x in bx..ex {
                    let at = ((y * image.width + x) * 3) as usize;
                    for (c, total) in sum.iter_mut().enumerate() {
                        *total += image.pixels[at + c] as u64;
                    }
                }
            }
            let count = ((ey - by) * (ex - bx)) as u64;
            let mean = sum.map(|total| (total / count) as u8);
            for y in by..ey {
                for x in bx..ex {
                    let at = ((y * image.width + x) * 3) as usize;
                    image.pixels[at..at + 3].copy_from_slice(&mean);
                }
            }
            bx = ex;
        }
        by = ey;
    }
    true
}

/// Encode as PNG.
pub fn png(image: &Rgb) -> Result<Vec<u8>, String> {
    let mut out = Vec::new();
    {
        let mut encoder = ::png::Encoder::new(&mut out, image.width, image.height);
        encoder.set_color(::png::ColorType::Rgb);
        encoder.set_depth(::png::BitDepth::Eight);
        let mut writer = encoder.write_header().map_err(|e| e.to_string())?;
        writer.write_image_data(&image.pixels).map_err(|e| e.to_string())?;
    }
    Ok(out)
}

#[cfg(test)]
mod tests {
    use super::*;

    fn tokens(w: u32, h: u32) -> u32 {
        w.div_ceil(PATCH) * h.div_ceil(PATCH)
    }

    #[test]
    fn fits_the_model_and_keeps_the_shape() {
        for (w, h) in [(2560, 1600), (1920, 1080), (3840, 2160), (1366, 768)] {
            let (fw, fh) = fit(w, h, 1568, 1568);
            assert!(fw.max(fh) <= 1568 && tokens(fw, fh) <= 1568, "{w}x{h} -> {fw}x{fh}");
            assert!((fw as f64 / fh as f64 - w as f64 / h as f64).abs() < 0.01);
        }
        assert_eq!(fit(800, 600, 1568, 1568), (800, 600));
    }

    #[test]
    fn shrinking_averages() {
        let image = Rgb { width: 2, height: 1, pixels: vec![0, 0, 0, 200, 100, 50] };
        assert_eq!(shrink(&image, 1, 1).pixels, vec![100, 50, 25]);
    }

    #[test]
    fn a_blurred_field_cannot_be_read() {
        let mut pixels = Vec::new();
        for i in 0..(24 * 24) {
            let v = if i % 2 == 0 { 0 } else { 255 };
            pixels.extend([v, v, v]);
        }
        let mut image = Rgb { width: 24, height: 24, pixels };
        assert!(blur(&mut image, Rect { x: 0, y: 0, width: 24, height: 24 }));
        let first = &image.pixels[0..3].to_vec();
        assert!(image.pixels.chunks(3).take(12).all(|p| p == first.as_slice()));
        assert!(!blur(&mut image, Rect { x: 30, y: 30, width: 5, height: 5 }));
    }

    #[test]
    fn png_round_numbers() {
        let image = Rgb { width: 3, height: 2, pixels: vec![10; 18] };
        let bytes = png(&image).unwrap();
        assert_eq!(&bytes[1..4], b"PNG");
    }
}
