#!/usr/bin/env python
# ============================================================================
# scripts/generate_synthetic_data.py - Generate synthetic dataset using Pure Pillow
# ============================================================================

import os
import random
import argparse
from pathlib import Path
from PIL import Image, ImageEnhance, ImageFilter, ImageOps
from tqdm import tqdm
import math

def augment_image(image):
    """
    Apply random augmentations using basic Pillow operations.
    - Rotate
    - Flip
    - Color (Brightness, Contrast, Color, Sharpness)
    - Blur/Noise
    """
    img = image.copy()
    
    # 1. Random Rotation
    angle = random.uniform(-180, 180)
    img = img.rotate(angle, expand=False, resample=Image.BICUBIC)
    
    # 2. Random Flips
    if random.random() > 0.5:
        img = ImageOps.mirror(img)
    if random.random() > 0.5:
        img = ImageOps.flip(img)
        
    # 3. Color Jitter
    # Brightness
    if random.random() > 0.3:
        enhancer = ImageEnhance.Brightness(img)
        img = enhancer.enhance(random.uniform(0.7, 1.3))
    
    # Contrast
    if random.random() > 0.3:
        enhancer = ImageEnhance.Contrast(img)
        img = enhancer.enhance(random.uniform(0.7, 1.3))
        
    # Color (Saturation)
    if random.random() > 0.3:
        enhancer = ImageEnhance.Color(img)
        img = enhancer.enhance(random.uniform(0.5, 1.5))
        
    # Sharpness
    if random.random() > 0.3:
        enhancer = ImageEnhance.Sharpness(img)
        img = enhancer.enhance(random.uniform(0.5, 2.0))
        
    # 4. Blur (Gaussian)
    if random.random() > 0.7:
        img = img.filter(ImageFilter.GaussianBlur(radius=random.uniform(0.5, 1.5)))
        
    return img

def generate_data(seed_dir: str, output_dir: str, target_count: int = 1000):
    """
    Generate synthetic dataset from seed images.
    """
    seed_path = Path(seed_dir)
    output_path = Path(output_dir)
    
    # Create output directories
    fresh_dir = output_path / 'fresh'
    rotten_dir = output_path / 'rotten'
    fresh_dir.mkdir(parents=True, exist_ok=True)
    rotten_dir.mkdir(parents=True, exist_ok=True)
    
    # Enable error logging
    error_log = open('generation_errors.log', 'w')
    
    # Clear existing data
    print("Clearing previous synthetic data...")
    try:
        for f in fresh_dir.glob('*'): f.unlink()
        for f in rotten_dir.glob('*'): f.unlink()
    except Exception as e:
        print(f"Warning clearing data: {e}")

    # Load seed images
    valid_extensions = {'.png', '.jpg', '.jpeg'}
    seeds = {'fresh': [], 'rotten': []}
    
    # Debug: List seed directory
    if not seed_path.exists():
        print(f"Error: Seed path {seed_path} does not exist.")
        return
        
    for item in seed_path.iterdir():
        if item.suffix.lower() in valid_extensions:
            if 'fresh' in item.name.lower():
                seeds['fresh'].append(item)
            elif 'rotten' in item.name.lower():
                seeds['rotten'].append(item)
    
    print(f"Found seeds - Fresh: {len(seeds['fresh'])}, Rotten: {len(seeds['rotten'])}")
    
    if len(seeds['fresh']) == 0:
        print("Warning: No Fresh seeds found!")
    if len(seeds['rotten']) == 0:
        print("Warning: No Rotten seeds found!")
    
    if len(seeds['fresh']) == 0 and len(seeds['rotten']) == 0:
        return

    # Calculate augmented images needed per class
    count_per_class = target_count // 2
    
    # Generate Fresh
    if seeds['fresh']:
        print(f"Generating {count_per_class} fresh images...")
        generated_count = 0
        pbar = tqdm(total=count_per_class)
        failures = 0
        
        while generated_count < count_per_class:
            seed_file = random.choice(seeds['fresh'])
            try:
                img = Image.open(seed_file).convert('RGB')
                aug_img = augment_image(img)
                
                save_name = f"synth_fresh_{generated_count:05d}_{seed_file.stem}.jpg"
                aug_img.save(fresh_dir / save_name, quality=90)
                
                generated_count += 1
                pbar.update(1)
                failures = 0
            except Exception as e:
                error_msg = f"Error processing {seed_file}: {e}\n"
                print(error_msg, end='')
                error_log.write(error_msg)
                failures += 1
                if failures > 100:
                     print("Too many failures fresh.")
                     break
        pbar.close()
    
    # Generate Rotten
    if seeds['rotten']:
        print(f"Generating {count_per_class} rotten images...")
        generated_count = 0
        pbar = tqdm(total=count_per_class)
        failures = 0
        
        while generated_count < count_per_class:
            seed_file = random.choice(seeds['rotten'])
            try:
                img = Image.open(seed_file).convert('RGB')
                aug_img = augment_image(img)
                
                save_name = f"synth_rotten_{generated_count:05d}_{seed_file.stem}.jpg"
                aug_img.save(rotten_dir / save_name, quality=90)
                
                generated_count += 1
                pbar.update(1)
                failures = 0
            except Exception as e:
                error_msg = f"Error processing {seed_file}: {e}\n"
                print(error_msg, end='')
                error_log.write(error_msg)
                failures += 1
                if failures > 100:
                     print("Too many failures rotten.")
                     break
        pbar.close()
        
    error_log.close()
    print("Done.")

if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--seed-dir', default='./data/seed')
    parser.add_argument('--output-dir', default='./data/processed')
    parser.add_argument('--count', type=int, default=1000)
    args = parser.parse_args()
    
    generate_data(args.seed_dir, args.output_dir, args.count)
