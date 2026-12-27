"""ComfyUI の API 形式のグラフ。8 GB の GPU で動くことを確かめた構成。出力ノードは '12'。
モデルのファイル名は config の models で変えられる（無ければ下の既定値）。"""

MODELS = {
    'anima_checkpoint': 'animagine-xl-4.0.safetensors',
    'klein_unet': 'flux-2-klein-4b-fp8.safetensors',
    'klein_text_encoder': 'qwen_3_4b.safetensors',
    'klein_vae': 'flux2-vae.safetensors',
    'wan_unet_gguf': 'Wan2.2-TI2V-5B-Q5_K_M.gguf',
    'wan_text_encoder': 'umt5_xxl_fp8_e4m3fn_scaled.safetensors',
    'wan_vae': 'wan2.2_vae.safetensors',
}


def _m(models, k):
    return (models or {}).get(k) or MODELS[k]


def anima(pos, neg, seed, w, h, steps, cfg, prefix, models=None):
    return {
        '1': {'class_type': 'CheckpointLoaderSimple', 'inputs': {'ckpt_name': _m(models, 'anima_checkpoint')}},
        '2': {'class_type': 'CLIPTextEncode', 'inputs': {'text': pos, 'clip': ['1', 1]}},
        '3': {'class_type': 'CLIPTextEncode', 'inputs': {'text': neg, 'clip': ['1', 1]}},
        '4': {'class_type': 'EmptyLatentImage', 'inputs': {'width': w, 'height': h, 'batch_size': 1}},
        '5': {'class_type': 'KSampler', 'inputs': {'model': ['1', 0], 'positive': ['2', 0], 'negative': ['3', 0], 'latent_image': ['4', 0],
              'seed': seed, 'steps': steps, 'cfg': cfg, 'sampler_name': 'euler_ancestral', 'scheduler': 'normal', 'denoise': 1.0}},
        '6': {'class_type': 'VAEDecode', 'inputs': {'samples': ['5', 0], 'vae': ['1', 2]}},
        '12': {'class_type': 'SaveImage', 'inputs': {'images': ['6', 0], 'filename_prefix': prefix}},
    }


def klein(pos, seed, w, h, steps, prefix, ref=None, models=None):
    g = {
        '1': {'class_type': 'UNETLoader', 'inputs': {'unet_name': _m(models, 'klein_unet'), 'weight_dtype': 'default'}},
        '2': {'class_type': 'CLIPLoader', 'inputs': {'clip_name': _m(models, 'klein_text_encoder'), 'type': 'flux2', 'device': 'default'}},
        '3': {'class_type': 'VAELoader', 'inputs': {'vae_name': _m(models, 'klein_vae')}},
        '4': {'class_type': 'CLIPTextEncode', 'inputs': {'text': pos, 'clip': ['2', 0]}},
        '5': {'class_type': 'EmptyFlux2LatentImage', 'inputs': {'width': w, 'height': h, 'batch_size': 1}},
        '6': {'class_type': 'Flux2Scheduler', 'inputs': {'steps': steps, 'width': w, 'height': h}},
        '7': {'class_type': 'KSamplerSelect', 'inputs': {'sampler_name': 'euler'}},
        '8': {'class_type': 'BasicGuider', 'inputs': {'model': ['1', 0], 'conditioning': ['4', 0]}},
        '9': {'class_type': 'RandomNoise', 'inputs': {'noise_seed': seed}},
        '10': {'class_type': 'SamplerCustomAdvanced', 'inputs': {'noise': ['9', 0], 'guider': ['8', 0], 'sampler': ['7', 0], 'sigmas': ['6', 0], 'latent_image': ['5', 0]}},
        '11': {'class_type': 'VAEDecode', 'inputs': {'samples': ['10', 0], 'vae': ['3', 0]}},
        '12': {'class_type': 'SaveImage', 'inputs': {'images': ['11', 0], 'filename_prefix': prefix}},
    }
    if ref:
        g['30'] = {'class_type': 'LoadImage', 'inputs': {'image': ref}}
        # 大きい写真やスクショでも VRAM に収まるように約 1 メガピクセルへ
        g['33'] = {'class_type': 'ImageScaleToTotalPixels', 'inputs': {'image': ['30', 0], 'upscale_method': 'lanczos', 'megapixels': 1.0, 'resolution_steps': 16}}
        g['31'] = {'class_type': 'VAEEncode', 'inputs': {'pixels': ['33', 0], 'vae': ['3', 0]}}
        g['32'] = {'class_type': 'ReferenceLatent', 'inputs': {'conditioning': ['4', 0], 'latent': ['31', 0]}}
        g['8']['inputs']['conditioning'] = ['32', 0]
    return g


def wan(pos, neg, seed, w, h, length, steps, cfg, prefix, image, models=None):
    return {
        '1': {'class_type': 'UnetLoaderGGUF', 'inputs': {'unet_name': _m(models, 'wan_unet_gguf')}},
        '2': {'class_type': 'CLIPLoader', 'inputs': {'clip_name': _m(models, 'wan_text_encoder'), 'type': 'wan', 'device': 'cpu'}},
        '3': {'class_type': 'VAELoader', 'inputs': {'vae_name': _m(models, 'wan_vae')}},
        '4': {'class_type': 'CLIPTextEncode', 'inputs': {'clip': ['2', 0], 'text': pos}},
        '5': {'class_type': 'CLIPTextEncode', 'inputs': {'clip': ['2', 0], 'text': neg}},
        '6': {'class_type': 'LoadImage', 'inputs': {'image': image}},
        '7': {'class_type': 'Wan22ImageToVideoLatent', 'inputs': {'vae': ['3', 0], 'width': w, 'height': h, 'length': length, 'batch_size': 1, 'start_image': ['6', 0]}},
        '8': {'class_type': 'ModelSamplingSD3', 'inputs': {'model': ['1', 0], 'shift': 8.0}},
        '9': {'class_type': 'KSampler', 'inputs': {'model': ['8', 0], 'positive': ['4', 0], 'negative': ['5', 0], 'latent_image': ['7', 0],
              'seed': seed, 'steps': steps, 'cfg': cfg, 'sampler_name': 'uni_pc', 'scheduler': 'simple', 'denoise': 1.0}},
        '10': {'class_type': 'VAEDecode', 'inputs': {'samples': ['9', 0], 'vae': ['3', 0]}},
        '11': {'class_type': 'CreateVideo', 'inputs': {'images': ['10', 0], 'fps': 24.0}},
        '12': {'class_type': 'SaveVideo', 'inputs': {'video': ['11', 0], 'filename_prefix': prefix, 'format': 'mp4', 'codec': 'h264'}},
    }
