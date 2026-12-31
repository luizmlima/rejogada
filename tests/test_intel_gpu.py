from recorder.intel_gpu import GpuSampler


def test_missing_gpu_is_reported_as_unknown(tmp_path):
    gpu = GpuSampler(tmp_path / 'drm', tmp_path / 'proc')
    state = gpu.read({10: (1, 0)}, [10])
    assert state == {'idle_ms': None, 'mhz': None, 'limited': None, 'hot': None, 'video_ns': None, 'render_ns': None}
    assert set(gpu.rates(state, state, 1).values()) == {None}


def test_reads_whole_gpu_and_only_the_video_engine_of_our_processes(tmp_path):
    gt = tmp_path / 'drm' / 'card0' / 'gt' / 'gt0'
    gt.mkdir(parents=True)
    (gt / 'rc6_residency_ms').write_text('1000\n')
    (gt / 'rps_act_freq_mhz').write_text('350\n')
    (gt / 'throttle_reason_status').write_text('1\n')
    (gt / 'throttle_reason_thermal').write_text('0\n')
    for pid, video in ((20, 500_000_000), (99, 9_000_000_000)):
        info = tmp_path / 'proc' / str(pid) / 'fdinfo'
        info.mkdir(parents=True)
        text = f'pos:\t0\ndrm-driver:\ti915\ndrm-client-id:\t7\ndrm-engine-render:\t123 ns\ndrm-engine-video:\t{video} ns\ndrm-engine-video-enhance:\t0 ns\n'
        (info / '5').write_text(text)
        (info / '6').write_text(text)  # a duplicated descriptor is the same client
        (info / '1').write_text('pos:\t0\n')
    gpu = GpuSampler(tmp_path / 'drm', tmp_path / 'proc')
    tree = {10: (1, 0), 20: (10, 0), 99: (1, 0)}
    first = gpu.read(tree, [10])
    assert first == {'idle_ms': 1000, 'mhz': 350, 'limited': 1, 'hot': 0, 'video_ns': 500_000_000, 'render_ns': 123}
    (gt / 'rc6_residency_ms').write_text('1500\n')
    # The encoder finished: its last reading is not lost.
    second = gpu.read({10: (1, 0)}, [10])
    assert gpu.rates(first, second, 2) == {'gpu_ocupada_pct': 75.0, 'gpu_video_pct': 0.0, 'gpu_render_pct': 0.0,
                                            'gpu_mhz': 350, 'gpu_limitada_pct': 100, 'gpu_limitada_calor_pct': 0}
