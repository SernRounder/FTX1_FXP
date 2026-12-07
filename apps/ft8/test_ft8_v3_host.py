#!/usr/bin/env python3
"""Comprehensive FSX V3.0.1 Host Verification Suite for FT8, FT4, and JS8 .ftx1app.

Tests:
  [1/7] FXV3 binary container audit (FT8.ftx1app, FT4.ftx1app, JS8.ftx1app)
  [2/7] FT8 real-world WAV deep decode (downloads/210703_133430.wav -> all 8 messages)
  [3/7] FT8 Fake-It Split TX->RX deep loopback + Auto QSO / Full Auto + independent ADIF
  [4/7] FT4 7.5s slot B TX->RX multi-signal deep subtraction decode + independent SD dir
  [5/7] JS8 Normal deep decode + JSC dictionary + soft keyboard + multi-frame continuation
  [6/7] UI interaction parity (4 pages, encoders, BAND/Radio/Clock popups, SWR fault, RX-only, BACK)
  [7/7] Bilingual ZH/EN V3 dark-glass screenshot export + zero 0x0000 chroma-key pixel audit
"""

from __future__ import annotations

import argparse
import ctypes
import _ctypes
import math
import os
import shutil
import struct
import sys
import tempfile
import wave
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

APP_DIR = Path(__file__).resolve().parent
REPO_V3 = APP_DIR.parents[1]
WORK_ROOT = REPO_V3.parent
TEST_WAV = WORK_ROOT / "downloads" / "210703_133430.wav"
DEFAULT_OUT_DIR = WORK_ROOT / "outputs" / "fsx-v3.0.1-test"
DEFAULT_SIM_DIR = DEFAULT_OUT_DIR / "sim_ft8"
DEFAULT_SHOT_DIR = DEFAULT_OUT_DIR / "screenshots_ft8_v3"
PREBUILT_JSC = WORK_ROOT / "outputs" / "fxp-v2.1-dev" / "sd" / "FTX-1" / "PLUGINS" / "DATA" / "ft8" / "JSC"

EXPECTED_FT8_WAV_MESSAGES = {
    "A92EE F5PSR -14",
    "CQ F5RXL IN94",
    "K1JT HA0DU KN07",
    "N1JFU EA6EE R-07",
    "N1PJT HB9CQK -10",
    "W1FC F5BZB -08",
    "WM3PEN EA6VQ -09",
    "XE2X HA2NP RR73",
}

FSX_V3_ABI_VERSION = 0x0301
FSX_V3_PLATFORM_VERSION = 0x00030001
FSX_V3_LANG_ZH = 1
FSX_V3_LANG_EN = 2

FSX_V3_OK = 0
FSX_V3_ERR_INVALID = -1
FSX_V3_ERR_NOT_FOUND = -2
FSX_V3_ERR_BUSY = -3
FSX_V3_ERR_UNSUPPORTED = -5

FSX_V3_MEM_READ = 1 << 0
FSX_V3_MEM_WRITE = 1 << 1
FSX_V3_MEM_CACHEABLE = 1 << 3
FSX_V3_CACHE_WRITEBACK = 1
FSX_V3_CACHE_DEVICE = 2

FSX_V3_TX_IDLE = 0
FSX_V3_TX_ARMED = 1
FSX_V3_TX_REQUESTING = 2
FSX_V3_TX_KEYED = 3
FSX_V3_TX_HANG = 4
FSX_V3_TX_DRAINING = 5
FSX_V3_TX_COOLDOWN = 6
FSX_V3_TX_FAULT = 7

FSX_V3_TX_FAULT_NONE = 0
FSX_V3_TX_FAULT_HIGH_SWR = 3

FSX_V3_KEY_RELEASE = 0
FSX_V3_KEY_PRESS = 1
FSX_V3_KEY_LONG_PRESS = 2

FT8_KEY_BAND = 0x0303
FT8_KEY_BACK = 0x030A
FT8_KEY_SUB_DIAL = 0x0320
FT8_KEY_SUB_DSP = 0x0321

FT8_ENC_SUB_DIAL = 1
FT8_ENC_SUB_DSP = 2

CAP_ALL_FULL = 0x0007FDEF
CAP_RX_ONLY = 0x00000D5F

SCREEN_W = 800
SCREEN_H = 480
FAKE_FB_SENTINEL = 0x60000000


def unload_dll(lib) -> None:
    try:
        _ctypes.FreeLibrary(lib._handle)
    except Exception:
        pass


# ============================================================================
# Exact ctypes mirror of sdk/include/fsx_v3_api.h (64-bit host)
# ============================================================================

class FsxMemRegion(ctypes.Structure):
    _fields_ = [
        ("base", ctypes.c_uint32),
        ("size", ctypes.c_uint32),
        ("flags", ctypes.c_uint32),
        ("cache_attribute", ctypes.c_uint32),
    ]


class FsxMemLease(ctypes.Structure):
    _fields_ = [
        ("token", ctypes.c_uint32),
        ("base", ctypes.c_void_p),
        ("size", ctypes.c_uint32),
        ("flags", ctypes.c_uint32),
        ("cache_attribute", ctypes.c_uint32),
    ]


class FsxFileStat(ctypes.Structure):
    _fields_ = [
        ("size", ctypes.c_uint32),
        ("is_dir", ctypes.c_uint8),
        ("attr", ctypes.c_uint8),
        ("reserved", ctypes.c_uint8 * 2),
    ]


class FsxAudioInfo(ctypes.Structure):
    _fields_ = [
        ("sample_rate_hz", ctypes.c_uint32),
        ("rx_total_samples", ctypes.c_uint32),
        ("rx_dropped_samples", ctypes.c_uint32),
        ("tx_underruns", ctypes.c_uint32),
        ("rx_ring_avail_slots", ctypes.c_uint16),
        ("tx_ring_free_samples", ctypes.c_uint16),
    ]


class FsxRadioStateEx(ctypes.Structure):
    _fields_ = [
        ("vfo_a_hz", ctypes.c_uint64),
        ("vfo_b_hz", ctypes.c_uint64),
        ("tx_vfo_hz", ctypes.c_uint64),
        ("gps_lat_e6", ctypes.c_int32),
        ("gps_lon_e6", ctypes.c_int32),
        ("filter_hz", ctypes.c_uint16),
        ("cw_pitch_hz", ctypes.c_uint16),
        ("tx_power_deciwatts", ctypes.c_uint16),
        ("swr_x100", ctypes.c_uint16),
        ("s_dbm", ctypes.c_int16),
        ("active_vfo", ctypes.c_uint8),
        ("mode", ctypes.c_uint8),
        ("s_meter_raw", ctypes.c_uint8),
        ("af_vol", ctypes.c_uint8),
        ("sql_level", ctypes.c_uint8),
        ("is_tx", ctypes.c_uint8),
        ("alc_percent", ctypes.c_uint8),
        ("vdd_deci_volts", ctypes.c_uint8),
        ("gps_valid", ctypes.c_uint8),
        ("tx_inhibited", ctypes.c_uint8),
        ("cw_wpm", ctypes.c_uint8),
        ("cw_tx_queued", ctypes.c_uint8),
        ("split_enabled", ctypes.c_uint8),
        ("spa_present", ctypes.c_uint8),
        ("my_call", ctypes.c_char * 16),
        ("my_grid", ctypes.c_char * 8),
        ("po_meter_raw", ctypes.c_uint8),
        ("po_meter_valid", ctypes.c_uint8),
        ("reserved_ex", ctypes.c_uint8 * 2),
    ]


class FsxRadioState(ctypes.Structure):
    _fields_ = [
        ("valid", ctypes.c_uint32),
        ("active_vfo", ctypes.c_uint32),
        ("tx_active", ctypes.c_uint32),
        ("main_freq_hz", ctypes.c_uint32),
        ("sub_freq_hz", ctypes.c_uint32),
        ("main_mode", ctypes.c_uint8),
        ("sub_mode", ctypes.c_uint8),
        ("main_s_raw", ctypes.c_uint8),
        ("main_s_cal", ctypes.c_uint8),
        ("sub_s_raw", ctypes.c_uint8),
        ("sub_s_cal", ctypes.c_uint8),
        ("sub_meter_raw", ctypes.c_uint8),
        ("last_opcode", ctypes.c_uint8),
    ]


class FsxTxParams(ctypes.Structure):
    _fields_ = [
        ("target_utc_us", ctypes.c_uint64),
        ("ptt_lead_ms", ctypes.c_uint16),
        ("hang_ms", ctypes.c_uint16),
        ("max_lease_ms", ctypes.c_uint32),
        ("max_swr_x100", ctypes.c_uint16),
        ("reserved", ctypes.c_uint16),
    ]


class FsxSwrStatus(ctypes.Structure):
    _fields_ = [
        ("hw_open", ctypes.c_uint8),
        ("state", ctypes.c_uint8),
        ("point", ctypes.c_uint8),
        ("span_idx", ctypes.c_uint8),
        ("error_code", ctypes.c_uint8),
        ("reserved", ctypes.c_uint8 * 3),
        ("center_hz", ctypes.c_uint64),
        ("vswr_x100", ctypes.c_uint16 * 101),
    ]


class FsxTimeSync(ctypes.Structure):
    _fields_ = [
        ("utc_us", ctypes.c_uint64),
        ("mono_us", ctypes.c_uint32),
        ("drift_ppb", ctypes.c_int32),
        ("source", ctypes.c_uint8),
        ("locked", ctypes.c_uint8),
        ("reserved", ctypes.c_uint8 * 2),
    ]


class FsxScopeFrame(ctypes.Structure):
    _fields_ = [
        ("seq", ctypes.c_uint32),
        ("capture_us", ctypes.c_uint32),
        ("hdr", ctypes.c_uint8 * 16),
        ("bins", ctypes.c_uint8 * 800),
        ("reserved", ctypes.c_uint8 * 4),
    ]


class FsxScopeInfo(ctypes.Structure):
    _fields_ = [
        ("enabled", ctypes.c_uint32),
        ("total_frames", ctypes.c_uint32),
        ("dropped_frames", ctypes.c_uint32),
        ("avail_slots", ctypes.c_uint32),
    ]


# Function pointer types
FN_GFX_CANVAS_ACQ = ctypes.CFUNCTYPE(ctypes.c_void_p)
FN_GFX_PRESENT = ctypes.CFUNCTYPE(ctypes.c_int32, ctypes.c_uint32, ctypes.c_uint32)
FN_GFX_BACKBUFFER = ctypes.CFUNCTYPE(ctypes.c_uint32)
FN_GFX_FILL_RECT = ctypes.CFUNCTYPE(None, ctypes.c_uint32, ctypes.c_uint32, ctypes.c_uint32,
                                    ctypes.c_uint32, ctypes.c_uint32, ctypes.c_uint16)
FN_GFX_BLIT_RECT = ctypes.CFUNCTYPE(None, ctypes.c_uint32, ctypes.POINTER(ctypes.c_uint16),
                                    ctypes.c_uint32, ctypes.c_uint32, ctypes.c_uint32,
                                    ctypes.c_uint32, ctypes.c_uint32)
FN_GFX_FILL_GRAD_V = ctypes.CFUNCTYPE(None, ctypes.c_uint32, ctypes.c_uint32, ctypes.c_uint32,
                                      ctypes.c_uint32, ctypes.c_uint32, ctypes.c_uint16, ctypes.c_uint16)
FN_GFX_FILL_RRECT = ctypes.CFUNCTYPE(None, ctypes.c_uint32, ctypes.c_int32, ctypes.c_int32,
                                     ctypes.c_int32, ctypes.c_int32, ctypes.c_int32,
                                     ctypes.c_uint16, ctypes.c_uint8)
FN_GFX_FILL_CIRCLE = ctypes.CFUNCTYPE(None, ctypes.c_uint32, ctypes.c_int32, ctypes.c_int32,
                                      ctypes.c_int32, ctypes.c_uint16, ctypes.c_uint8)
FN_GFX_UTF8_SCALE = ctypes.CFUNCTYPE(None, ctypes.c_uint32, ctypes.c_int32, ctypes.c_int32,
                                     ctypes.c_char_p, ctypes.c_uint16, ctypes.c_uint32)
FN_GFX_FROSTED = ctypes.CFUNCTYPE(None, ctypes.c_uint32, ctypes.c_int32, ctypes.c_int32,
                                  ctypes.c_int32, ctypes.c_int32, ctypes.c_int32,
                                  ctypes.c_uint16, ctypes.c_uint8)
FN_GFX_UTF8 = ctypes.CFUNCTYPE(None, ctypes.c_uint32, ctypes.c_uint32, ctypes.c_uint32,
                               ctypes.c_char_p, ctypes.c_uint16)
FN_GFX_TEXT_AA = ctypes.CFUNCTYPE(None, ctypes.c_uint32, ctypes.c_int32, ctypes.c_int32,
                                  ctypes.c_char_p, ctypes.c_uint16, ctypes.c_uint32)
FN_GFX_MEASURE_AA = ctypes.CFUNCTYPE(ctypes.c_uint32, ctypes.c_char_p, ctypes.c_uint32)
FN_GFX_SCREENSHOT = ctypes.CFUNCTYPE(ctypes.c_int32)

FN_FS_OPEN = ctypes.CFUNCTYPE(ctypes.c_uint32, ctypes.c_char_p, ctypes.c_char_p)
FN_FS_READ = ctypes.CFUNCTYPE(ctypes.c_int32, ctypes.c_uint32, ctypes.c_void_p, ctypes.c_uint32, ctypes.POINTER(ctypes.c_uint32))
FN_FS_WRITE = ctypes.CFUNCTYPE(ctypes.c_int32, ctypes.c_uint32, ctypes.c_void_p, ctypes.c_uint32, ctypes.POINTER(ctypes.c_uint32))
FN_FS_SEEK = ctypes.CFUNCTYPE(ctypes.c_int32, ctypes.c_uint32, ctypes.c_int32, ctypes.c_int32)
FN_FS_CLOSE = ctypes.CFUNCTYPE(ctypes.c_int32, ctypes.c_uint32)
FN_FS_MOUNTED = ctypes.CFUNCTYPE(ctypes.c_uint32)
FN_FS_OPENDIR = ctypes.CFUNCTYPE(ctypes.c_uint32, ctypes.c_char_p)
FN_FS_READDIR = ctypes.CFUNCTYPE(ctypes.c_int32, ctypes.c_uint32, ctypes.c_char_p, ctypes.c_uint32, ctypes.POINTER(ctypes.c_uint8))
FN_FS_CLOSEDIR = ctypes.CFUNCTYPE(ctypes.c_int32, ctypes.c_uint32)
FN_FS_MKDIR = ctypes.CFUNCTYPE(ctypes.c_int32, ctypes.c_char_p)
FN_FS_REMOVE = ctypes.CFUNCTYPE(ctypes.c_int32, ctypes.c_char_p)
FN_FS_RENAME = ctypes.CFUNCTYPE(ctypes.c_int32, ctypes.c_char_p, ctypes.c_char_p)
FN_FS_STAT = ctypes.CFUNCTYPE(ctypes.c_int32, ctypes.c_char_p, ctypes.POINTER(FsxFileStat))
FN_FS_TELL = ctypes.CFUNCTYPE(ctypes.c_int32, ctypes.c_uint32)

FN_IN_TOUCH = ctypes.CFUNCTYPE(ctypes.c_uint32, ctypes.POINTER(ctypes.c_int32), ctypes.POINTER(ctypes.c_int32))
FN_IN_KEYS = ctypes.CFUNCTYPE(ctypes.c_uint32, ctypes.POINTER(ctypes.c_uint16))
FN_IN_POP_KEY = ctypes.CFUNCTYPE(ctypes.c_uint32, ctypes.POINTER(ctypes.c_uint16), ctypes.POINTER(ctypes.c_uint8))
FN_IN_ENC = ctypes.CFUNCTYPE(ctypes.c_int32, ctypes.c_uint32)
FN_IN_CLAIM = ctypes.CFUNCTYPE(ctypes.c_uint32, ctypes.c_uint32)
FN_IN_BACK = ctypes.CFUNCTYPE(ctypes.c_uint32)
FN_IN_DIAG = ctypes.CFUNCTYPE(ctypes.c_uint32, ctypes.POINTER(ctypes.c_int32), ctypes.POINTER(ctypes.c_int32),
                              ctypes.POINTER(ctypes.c_int32), ctypes.POINTER(ctypes.c_int32), ctypes.POINTER(ctypes.c_uint32))
FN_IN_BACK_MODE = ctypes.CFUNCTYPE(ctypes.c_uint32, ctypes.c_uint32)
FN_IN_PASSTHRU = ctypes.CFUNCTYPE(ctypes.c_uint32, ctypes.c_uint32)
FN_IN_BEEP = ctypes.CFUNCTYPE(ctypes.c_int32, ctypes.c_uint32)

FN_TIME_U32 = ctypes.CFUNCTYPE(ctypes.c_uint32)
FN_TIME_DELAY = ctypes.CFUNCTYPE(None, ctypes.c_int32)
FN_TIME_RTC = ctypes.CFUNCTYPE(ctypes.c_uint32, ctypes.POINTER(ctypes.c_uint8))

FN_MEM_REGIONS = ctypes.CFUNCTYPE(ctypes.c_uint32, ctypes.POINTER(FsxMemRegion), ctypes.c_uint32)
FN_MEM_LEASE = ctypes.CFUNCTYPE(ctypes.c_int32, ctypes.c_uint32, ctypes.c_uint32, ctypes.c_uint32, ctypes.POINTER(FsxMemLease))
FN_MEM_RELEASE = ctypes.CFUNCTYPE(ctypes.c_int32, ctypes.c_uint32)
FN_MEM_ALLOC = ctypes.CFUNCTYPE(ctypes.c_void_p, ctypes.c_uint32, ctypes.c_uint32)
FN_MEM_AVAIL = ctypes.CFUNCTYPE(ctypes.c_uint32)

FN_AUD_ARM = ctypes.CFUNCTYPE(ctypes.c_uint32, ctypes.POINTER(ctypes.c_int16), ctypes.c_uint32)
FN_AUD_DISARM = ctypes.CFUNCTYPE(None)
FN_AUD_STATUS = ctypes.CFUNCTYPE(None, ctypes.POINTER(ctypes.c_uint32), ctypes.POINTER(ctypes.c_uint32),
                                 ctypes.POINTER(ctypes.c_uint32), ctypes.POINTER(ctypes.c_uint32),
                                 ctypes.POINTER(ctypes.c_uint32), ctypes.POINTER(ctypes.c_uint32))
FN_AUD_RATE = ctypes.CFUNCTYPE(ctypes.c_int32, ctypes.c_uint32)
FN_AUD_RING_EN = ctypes.CFUNCTYPE(ctypes.c_int32, ctypes.c_uint32)
FN_AUD_RX_READ = ctypes.CFUNCTYPE(ctypes.c_uint32, ctypes.POINTER(ctypes.c_int16), ctypes.c_uint32,
                                  ctypes.POINTER(ctypes.c_uint32), ctypes.POINTER(ctypes.c_uint32))
FN_AUD_INFO = ctypes.CFUNCTYPE(None, ctypes.POINTER(FsxAudioInfo))

FN_RAD_SNAP = ctypes.CFUNCTYPE(ctypes.c_uint32, ctypes.POINTER(FsxRadioState))
FN_RAD_EX = ctypes.CFUNCTYPE(ctypes.c_int32, ctypes.POINTER(FsxRadioStateEx))
FN_RAD_FREQ = ctypes.CFUNCTYPE(ctypes.c_int32, ctypes.c_uint8, ctypes.c_uint64)
FN_RAD_MODE = ctypes.CFUNCTYPE(ctypes.c_int32, ctypes.c_uint8, ctypes.c_uint8)
FN_RAD_FILT = ctypes.CFUNCTYPE(ctypes.c_int32, ctypes.c_uint16)
FN_RAD_PWR = ctypes.CFUNCTYPE(ctypes.c_int32, ctypes.c_uint16)
FN_RAD_SPLIT = ctypes.CFUNCTYPE(ctypes.c_int32, ctypes.c_int32, ctypes.c_uint64)
FN_RAD_CAT = ctypes.CFUNCTYPE(ctypes.c_int32, ctypes.c_char_p, ctypes.c_char_p, ctypes.c_uint32, ctypes.c_uint32)

FN_SYS_U32 = ctypes.CFUNCTYPE(ctypes.c_uint32)
FN_SYS_VOID = ctypes.CFUNCTYPE(None)
FN_SYS_MEMINFO = ctypes.CFUNCTYPE(ctypes.c_uint32, ctypes.POINTER(ctypes.c_uint32), ctypes.POINTER(ctypes.c_uint32),
                                  ctypes.POINTER(ctypes.c_uint32), ctypes.POINTER(ctypes.c_uint32),
                                  ctypes.POINTER(ctypes.c_uint32), ctypes.POINTER(ctypes.c_uint32))
FN_SYS_FSERR = ctypes.CFUNCTYPE(ctypes.c_int32)
FN_SYS_FSSTR = ctypes.CFUNCTYPE(ctypes.c_char_p, ctypes.c_int32)

FN_TX_I32 = ctypes.CFUNCTYPE(ctypes.c_int32)
FN_TX_START = ctypes.CFUNCTYPE(ctypes.c_int32, ctypes.POINTER(FsxTxParams), ctypes.POINTER(ctypes.c_uint32))
FN_TX_SPACE = ctypes.CFUNCTYPE(ctypes.c_uint32)
FN_TX_WRITE = ctypes.CFUNCTYPE(ctypes.c_uint32, ctypes.POINTER(ctypes.c_int16), ctypes.c_uint32)
FN_TX_ABORT = ctypes.CFUNCTYPE(None)
FN_TX_CWKEY = ctypes.CFUNCTYPE(ctypes.c_int32, ctypes.c_int32, ctypes.c_uint8)
FN_TX_CWTEXT = ctypes.CFUNCTYPE(ctypes.c_int32, ctypes.c_char_p, ctypes.c_uint8)
FN_TX_SWR = ctypes.CFUNCTYPE(ctypes.c_int32, ctypes.c_uint8)
FN_TX_SWR_POLL = ctypes.CFUNCTYPE(ctypes.c_int32, ctypes.POINTER(FsxSwrStatus))

FN_UTC_U32 = ctypes.CFUNCTYPE(ctypes.c_uint32)
FN_UTC_SYNC = ctypes.CFUNCTYPE(ctypes.c_int32, ctypes.POINTER(FsxTimeSync))
FN_UTC_ADJ = ctypes.CFUNCTYPE(ctypes.c_int32, ctypes.c_int32)


class FsxGfxApi(ctypes.Structure):
    _fields_ = [
        ("struct_size", ctypes.c_uint32), ("version", ctypes.c_uint32),
        ("canvas_acquire", FN_GFX_CANVAS_ACQ),
        ("present", FN_GFX_PRESENT),
        ("backbuffer", FN_GFX_BACKBUFFER),
        ("fill_rect", FN_GFX_FILL_RECT),
        ("blit_rect", FN_GFX_BLIT_RECT),
        ("fill_grad_v", FN_GFX_FILL_GRAD_V),
        ("fill_rrect_aa", FN_GFX_FILL_RRECT),
        ("fill_circle_aa", FN_GFX_FILL_CIRCLE),
        ("draw_utf8_scale", FN_GFX_UTF8_SCALE),
        ("frosted_rrect", FN_GFX_FROSTED),
        ("draw_utf8", FN_GFX_UTF8),
        ("draw_text_aa", FN_GFX_TEXT_AA),
        ("measure_text_aa", FN_GFX_MEASURE_AA),
        ("screenshot_request", FN_GFX_SCREENSHOT),
        ("reserved", ctypes.c_void_p * 4),
    ]


class FsxFsApi(ctypes.Structure):
    _fields_ = [
        ("struct_size", ctypes.c_uint32), ("version", ctypes.c_uint32),
        ("open", FN_FS_OPEN), ("read", FN_FS_READ), ("write", FN_FS_WRITE),
        ("seek", FN_FS_SEEK), ("close", FN_FS_CLOSE), ("mounted", FN_FS_MOUNTED),
        ("opendir", FN_FS_OPENDIR), ("readdir", FN_FS_READDIR), ("closedir", FN_FS_CLOSEDIR),
        ("mkdir", FN_FS_MKDIR), ("remove", FN_FS_REMOVE), ("rename", FN_FS_RENAME),
        ("stat", FN_FS_STAT), ("tell", FN_FS_TELL),
        ("reserved", ctypes.c_void_p * 4),
    ]


class FsxInputApi(ctypes.Structure):
    _fields_ = [
        ("struct_size", ctypes.c_uint32), ("version", ctypes.c_uint32),
        ("poll_touch", FN_IN_TOUCH), ("poll_keys", FN_IN_KEYS),
        ("pop_key_event", FN_IN_POP_KEY), ("poll_encoder", FN_IN_ENC),
        ("encoder_claim", FN_IN_CLAIM), ("back_pending", FN_IN_BACK),
        ("get_touch_diag", FN_IN_DIAG), ("set_back_mode", FN_IN_BACK_MODE),
        ("set_key_passthrough", FN_IN_PASSTHRU), ("beep", FN_IN_BEEP),
        ("reserved", ctypes.c_void_p * 4),
    ]


class FsxTimeApi(ctypes.Structure):
    _fields_ = [
        ("struct_size", ctypes.c_uint32), ("version", ctypes.c_uint32),
        ("pmccntr_read", FN_TIME_U32), ("uptime_ticks", FN_TIME_U32),
        ("delay_ticks", FN_TIME_DELAY), ("rtc_bcd", FN_TIME_RTC),
        ("timezone_index", FN_TIME_U32),
        ("reserved", ctypes.c_void_p * 4),
    ]


class FsxMemApi(ctypes.Structure):
    _fields_ = [
        ("struct_size", ctypes.c_uint32), ("version", ctypes.c_uint32),
        ("regions", FN_MEM_REGIONS), ("lease", FN_MEM_LEASE),
        ("release", FN_MEM_RELEASE), ("pool_alloc", FN_MEM_ALLOC),
        ("pool_avail", FN_MEM_AVAIL),
        ("reserved", ctypes.c_void_p * 4),
    ]


class FsxRtosApi(ctypes.Structure):
    _fields_ = [
        ("struct_size", ctypes.c_uint32), ("version", ctypes.c_uint32),
        ("task_create", ctypes.c_void_p), ("task_wait", ctypes.c_void_p),
        ("task_request_stop", ctypes.c_void_p), ("task_should_stop", ctypes.c_void_p),
        ("sem_create", ctypes.c_void_p), ("sem_delete", ctypes.c_void_p),
        ("sem_wait", ctypes.c_void_p), ("sem_signal", ctypes.c_void_p),
        ("flg_create", ctypes.c_void_p), ("flg_delete", ctypes.c_void_p),
        ("flg_set", ctypes.c_void_p), ("flg_clear", ctypes.c_void_p),
        ("flg_wait", ctypes.c_void_p),
        ("reserved", ctypes.c_void_p * 4),
    ]


class FsxDspApi(ctypes.Structure):
    _fields_ = [
        ("struct_size", ctypes.c_uint32), ("version", ctypes.c_uint32),
        ("reserved", ctypes.c_void_p * 8),
    ]


class FsxAudioApi(ctypes.Structure):
    _fields_ = [
        ("struct_size", ctypes.c_uint32), ("version", ctypes.c_uint32),
        ("arm_rx", FN_AUD_ARM), ("disarm_rx", FN_AUD_DISARM),
        ("rx_status", FN_AUD_STATUS), ("set_sample_rate", FN_AUD_RATE),
        ("rx_ring_enable", FN_AUD_RING_EN), ("rx_read", FN_AUD_RX_READ),
        ("stream_info", FN_AUD_INFO),
        ("reserved", ctypes.c_void_p * 4),
    ]


class FsxRadioApi(ctypes.Structure):
    _fields_ = [
        ("struct_size", ctypes.c_uint32), ("version", ctypes.c_uint32),
        ("snapshot", FN_RAD_SNAP), ("get_state_ex", FN_RAD_EX),
        ("set_freq_hz", FN_RAD_FREQ), ("set_mode", FN_RAD_MODE),
        ("set_filter_hz", FN_RAD_FILT), ("set_tx_power_dw", FN_RAD_PWR),
        ("set_split_hz", FN_RAD_SPLIT), ("cat_rpc", FN_RAD_CAT),
        ("reserved", ctypes.c_void_p * 3),
    ]


class FsxSysApi(ctypes.Structure):
    _fields_ = [
        ("struct_size", ctypes.c_uint32), ("version", ctypes.c_uint32),
        ("lang", FN_SYS_U32), ("platform_version", FN_SYS_U32),
        ("exit_requested", FN_SYS_U32), ("request_exit", FN_SYS_VOID),
        ("vfp_enabled", FN_SYS_U32), ("vfp_fpsid", FN_SYS_U32),
        ("main_msg_count", FN_SYS_U32), ("check_canary", FN_SYS_U32),
        ("exit_reboot", FN_SYS_VOID), ("memory_info", FN_SYS_MEMINFO),
        ("trusted_diagnostic", ctypes.c_uint32), ("capabilities", ctypes.c_uint32),
        ("name_zh", ctypes.c_char_p), ("name_en", ctypes.c_char_p),
        ("summary_zh", ctypes.c_char_p), ("summary_en", ctypes.c_char_p),
        ("fs_last_error", FN_SYS_FSERR), ("fs_error_string", FN_SYS_FSSTR),
        ("reserved", ctypes.c_void_p * 4),
    ]


class FsxTxApi(ctypes.Structure):
    _fields_ = [
        ("struct_size", ctypes.c_uint32), ("version", ctypes.c_uint32),
        ("available", FN_TX_I32), ("start", FN_TX_START),
        ("space", FN_TX_SPACE), ("write", FN_TX_WRITE),
        ("end", FN_TX_I32), ("abort", FN_TX_ABORT),
        ("state", FN_TX_I32), ("fault_reason", FN_TX_I32),
        ("cw_key", FN_TX_CWKEY), ("cw_send_text", FN_TX_CWTEXT),
        ("cw_abort", FN_TX_ABORT),
        ("swr_open", FN_TX_SWR), ("swr_start", FN_TX_SWR),
        ("swr_stop", FN_TX_I32), ("swr_close", FN_TX_I32),
        ("swr_poll", FN_TX_SWR_POLL),
        ("clear_fault", FN_TX_I32),
        ("reserved", ctypes.c_void_p * 4),
    ]


class FsxUtcApi(ctypes.Structure):
    _fields_ = [
        ("struct_size", ctypes.c_uint32), ("version", ctypes.c_uint32),
        ("now_ms", FN_UTC_U32), ("now_us", FN_UTC_U32),
        ("get_utc_sync", FN_UTC_SYNC), ("adjust_utc_ms", FN_UTC_ADJ),
        ("reserved", ctypes.c_void_p * 4),
    ]


class FsxScopeApi(ctypes.Structure):
    _fields_ = [
        ("struct_size", ctypes.c_uint32), ("version", ctypes.c_uint32),
        ("rx_enable", ctypes.c_void_p), ("rx_read", ctypes.c_void_p),
        ("stream_info", ctypes.c_void_p),
        ("reserved", ctypes.c_void_p * 4),
    ]


class FsxV3Ctx(ctypes.Structure):
    _fields_ = [
        ("abi_version", ctypes.c_uint32),
        ("struct_size", ctypes.c_uint32),
        ("capabilities", ctypes.c_uint64),
        ("language", ctypes.c_uint32),
        ("platform_version", ctypes.c_uint32),
        ("gfx", FsxGfxApi),
        ("fs", FsxFsApi),
        ("input", FsxInputApi),
        ("time", FsxTimeApi),
        ("mem", FsxMemApi),
        ("rtos", FsxRtosApi),
        ("dsp", FsxDspApi),
        ("audio", FsxAudioApi),
        ("radio", FsxRadioApi),
        ("sys", FsxSysApi),
        ("tx", FsxTxApi),
        ("utc", FsxUtcApi),
        ("scope", FsxScopeApi),
    ]


# ============================================================================
# Software V3.0.1 Platform Mock (PIL RGB565 Framebuffer + Strict Audits)
# ============================================================================

def rgb565_to_rgb888(c: int) -> tuple[int, int, int]:
    return (((c >> 11) & 0x1F) * 255 // 31, ((c >> 5) & 0x3F) * 255 // 63, (c & 0x1F) * 255 // 31)


def load_ui_fonts() -> tuple[ImageFont.FreeTypeFont | ImageFont.ImageFont, ...]:
    candidates = [
        r"C:\Windows\Fonts\msyh.ttc",
        r"C:\Windows\Fonts\msyhbd.ttc",
        r"C:\Windows\Fonts\simhei.ttf",
        r"C:\Windows\Fonts\segoeui.ttf",
    ]
    for path in candidates:
        if os.path.exists(path):
            try:
                return (
                    ImageFont.truetype(path, 14),
                    ImageFont.truetype(path, 18),
                    ImageFont.truetype(path, 36),
                )
            except Exception:
                pass
    d = ImageFont.load_default()
    return (d, d, d)


class MockFsxV3Host:
    def __init__(self, sd_root: Path, lang: int = FSX_V3_LANG_EN,
                 rx_only: bool = False, render_fb: bool = True) -> None:
        self.sd_root = sd_root
        self.lang = lang
        self.rx_only = rx_only
        self.render_fb = render_fb
        self.fonts = load_ui_fonts()
        self.img = Image.new("RGB", (SCREEN_W, SCREEN_H), (8, 8, 24))
        self.draw = ImageDraw.Draw(self.img)
        self.zero_color_writes = 0
        self.presents = 0

        # Clock: start cleanly at 2026-12-06 12:00:00.000 UTC
        self.utc_us = 1796558400_000_000
        self.mono_us = 0
        self.utc_source = 0

        # Audio RX/TX state
        self.sample_rate = 16000
        self.rx_ring_enabled = 0
        self.rx_queue: list[int] = []
        self.rx_total = 0
        self.tx_state = FSX_V3_TX_IDLE
        self.tx_fault = FSX_V3_TX_FAULT_NONE
        self.tx_pcm: list[int] = []
        self.tx_start_count = 0
        self.tx_end_time_ms = 0
        self.last_tx_target_utc_us = 0

        # Radio state
        self.radio = FsxRadioStateEx()
        self.radio.vfo_a_hz = 14_074_000
        self.radio.vfo_b_hz = 14_074_000
        self.radio.tx_vfo_hz = 14_074_000
        self.radio.filter_hz = 3000
        self.radio.tx_power_deciwatts = 50  # 5.0W
        self.radio.swr_x100 = 120
        self.radio.mode = 9  # DATA-U
        self.radio.s_meter_raw = 96
        self.radio.vdd_deci_volts = 126
        self.radio.my_call = b"BG5XYZ"
        self.radio.my_grid = b"PM01"

        # Input queues
        self.touch_down = 0
        self.touch_x = 0
        self.touch_y = 0
        self.key_events: list[tuple[int, int]] = []
        self.enc_deltas = [0] * 5
        self.beeps = 0
        self.claimed_encoders = 0
        self.back_mode = 0

        # Memory regions & lease audit
        self.region_specs = [
            (0x60900000, 72 * 1024, FSX_V3_MEM_READ | FSX_V3_MEM_WRITE | FSX_V3_MEM_CACHEABLE, FSX_V3_CACHE_WRITEBACK),
            (0x60920000, 80 * 1024, FSX_V3_MEM_READ | FSX_V3_MEM_WRITE | FSX_V3_MEM_CACHEABLE, FSX_V3_CACHE_WRITEBACK),
            (0x60A00000, 750 * 1024, FSX_V3_MEM_READ | FSX_V3_MEM_WRITE, FSX_V3_CACHE_DEVICE),
            (0x60B00000, 750 * 1024, FSX_V3_MEM_READ | FSX_V3_MEM_WRITE, FSX_V3_CACHE_DEVICE),
            (0x60C00000, 610 * 1024, FSX_V3_MEM_READ | FSX_V3_MEM_WRITE, FSX_V3_CACHE_DEVICE),
        ]
        self.leases: dict[int, ctypes.Array] = {}
        self.next_lease_token = 1

        # FS single-open handle audit & legacy path guard
        self.open_files: dict[int, object] = {}
        self.max_concurrent_files = 0
        self.next_file_id = 1
        self.accessed_paths: list[str] = []

        self._callbacks: list[object] = []
        self.ctx = self._build_ctx()

    def _keep(self, cb):
        self._callbacks.append(cb)
        return cb

    def _map_path(self, raw_path: bytes) -> Path:
        p = raw_path.decode("ascii", errors="replace")
        self.accessed_paths.append(p)
        assert "PLUGINS" not in p.upper(), f"Forbidden legacy v2 path accessed: {p}"
        rel = p.replace("\\", "/")
        if rel.startswith("I:/") or rel.startswith("i:/"):
            rel = rel[3:]
        elif rel.startswith("/"):
            rel = rel[1:]
        return self.sd_root / rel

    def _check_col(self, col: int) -> tuple[int, int, int]:
        if col == 0:
            self.zero_color_writes += 1
        return rgb565_to_rgb888(col)

    def _build_ctx(self) -> FsxV3Ctx:
        c = FsxV3Ctx()
        c.abi_version = FSX_V3_ABI_VERSION
        c.struct_size = ctypes.sizeof(FsxV3Ctx)
        c.capabilities = CAP_RX_ONLY if self.rx_only else CAP_ALL_FULL
        c.language = self.lang
        c.platform_version = FSX_V3_PLATFORM_VERSION

        # --- GFX ---
        def gfx_canvas_acq():
            return None  # Force direct backbuffer V3 path just like >18 KiB apps on hardware!

        def gfx_backbuffer():
            return FAKE_FB_SENTINEL

        def gfx_present(y, h):
            self.presents += 1
            return FSX_V3_OK

        def gfx_fill_rect(fb, x, y, w, h, col):
            assert fb == FAKE_FB_SENTINEL, f"Bad fb handle: 0x{fb:X}"
            rgb = self._check_col(col)
            if self.render_fb and w > 0 and h > 0:
                self.draw.rectangle([x, y, x + w - 1, y + h - 1], fill=rgb)

        def gfx_blit_rect(fb, src, dx, dy, w, h, stride):
            assert fb == FAKE_FB_SENTINEL
            if not self.render_fb or w == 0 or h == 0:
                return
            buf = bytearray(w * h * 3)
            for r in range(h):
                row_off = r * stride
                for col_i in range(w):
                    px = src[row_off + col_i]
                    if px == 0:
                        self.zero_color_writes += 1
                    idx = (r * w + col_i) * 3
                    buf[idx] = ((px >> 11) & 0x1F) * 255 // 31
                    buf[idx + 1] = ((px >> 5) & 0x3F) * 255 // 63
                    buf[idx + 2] = (px & 0x1F) * 255 // 31
            patch = Image.frombytes("RGB", (w, h), bytes(buf))
            self.img.paste(patch, (dx, dy))

        def gfx_fill_grad_v(fb, x, y, w, h, top, bot):
            assert fb == FAKE_FB_SENTINEL
            self._check_col(top)
            self._check_col(bot)
            if self.render_fb and w > 0 and h > 0:
                self.draw.rectangle([x, y, x + w - 1, y + h - 1], fill=rgb565_to_rgb888(top))

        def gfx_fill_rrect(fb, x, y, w, h, r, col, alpha):
            assert fb == FAKE_FB_SENTINEL
            rgb = self._check_col(col)
            if self.render_fb and w > 0 and h > 0:
                rad = max(0, min(r, w // 2, h // 2))
                self.draw.rounded_rectangle([x, y, x + w - 1, y + h - 1], radius=rad, fill=rgb)

        def gfx_fill_circle(fb, cx_q8, cy_q8, rad_q8, col, alpha):
            assert fb == FAKE_FB_SENTINEL
            rgb = self._check_col(col)
            if self.render_fb:
                cx, cy, rad = cx_q8 // 256, cy_q8 // 256, max(1, rad_q8 // 256)
                self.draw.ellipse([cx - rad, cy - rad, cx + rad, cy + rad], fill=rgb)

        def gfx_draw_text_aa(fb, x, y, txt, col, size_id):
            assert fb == FAKE_FB_SENTINEL
            rgb = self._check_col(col)
            if self.render_fb and txt:
                s = txt.decode("utf-8", errors="replace")
                f = self.fonts[size_id if size_id < 3 else 0]
                self.draw.text((x, y + 3), s, fill=rgb, font=f)

        def gfx_measure_aa(txt, size_id):
            if not txt:
                return 0
            s = txt.decode("utf-8", errors="replace")
            f = self.fonts[size_id if size_id < 3 else 0]
            try:
                bbox = self.draw.textbbox((0, 0), s, font=f)
                return max(0, int(bbox[2] - bbox[0]))
            except Exception:
                return len(s) * (10 if size_id == 1 else 8)

        c.gfx.struct_size = ctypes.sizeof(FsxGfxApi)
        c.gfx.version = 3
        c.gfx.canvas_acquire = self._keep(FN_GFX_CANVAS_ACQ(gfx_canvas_acq))
        c.gfx.present = self._keep(FN_GFX_PRESENT(gfx_present))
        c.gfx.backbuffer = self._keep(FN_GFX_BACKBUFFER(gfx_backbuffer))
        c.gfx.fill_rect = self._keep(FN_GFX_FILL_RECT(gfx_fill_rect))
        c.gfx.blit_rect = self._keep(FN_GFX_BLIT_RECT(gfx_blit_rect))
        c.gfx.fill_grad_v = self._keep(FN_GFX_FILL_GRAD_V(gfx_fill_grad_v))
        c.gfx.fill_rrect_aa = self._keep(FN_GFX_FILL_RRECT(gfx_fill_rrect))
        c.gfx.fill_circle_aa = self._keep(FN_GFX_FILL_CIRCLE(gfx_fill_circle))
        c.gfx.draw_text_aa = self._keep(FN_GFX_TEXT_AA(gfx_draw_text_aa))
        c.gfx.measure_text_aa = self._keep(FN_GFX_MEASURE_AA(gfx_measure_aa))

        # --- FS ---
        def fs_open(path, mode):
            p = self._map_path(path)
            m = mode.decode("ascii")
            py_m = {"r": "rb", "rb": "rb", "w": "wb", "wb": "wb", "a": "ab", "ab": "ab"}.get(m, "rb")
            if "w" in py_m or "a" in py_m:
                p.parent.mkdir(parents=True, exist_ok=True)
            try:
                f = open(p, py_m)
            except OSError:
                return 0
            fid = self.next_file_id
            self.next_file_id += 1
            self.open_files[fid] = f
            self.max_concurrent_files = max(self.max_concurrent_files, len(self.open_files))
            return fid

        def fs_read(fid, buf, nbytes, out_read):
            f = self.open_files.get(fid)
            if not f:
                return FSX_V3_ERR_INVALID
            data = f.read(nbytes)
            if data:
                ctypes.memmove(buf, data, len(data))
            if out_read:
                out_read[0] = len(data)
            return FSX_V3_OK

        def fs_write(fid, buf, nbytes, out_wr):
            f = self.open_files.get(fid)
            if not f:
                return FSX_V3_ERR_INVALID
            data = ctypes.string_at(buf, nbytes)
            f.write(data)
            if out_wr:
                out_wr[0] = len(data)
            return FSX_V3_OK

        def fs_seek(fid, off, origin):
            f = self.open_files.get(fid)
            if not f:
                return FSX_V3_ERR_INVALID
            f.seek(off, origin)
            return FSX_V3_OK

        def fs_close(fid):
            f = self.open_files.pop(fid, None)
            if not f:
                return FSX_V3_ERR_INVALID
            f.close()
            return FSX_V3_OK

        def fs_mounted():
            return 1

        def fs_mkdir(path):
            self._map_path(path).mkdir(parents=True, exist_ok=True)
            return FSX_V3_OK

        def fs_remove(path):
            p = self._map_path(path)
            try:
                p.unlink()
                return FSX_V3_OK
            except OSError:
                return FSX_V3_ERR_NOT_FOUND

        def fs_rename(old_p, new_p):
            p1, p2 = self._map_path(old_p), self._map_path(new_p)
            try:
                p1.replace(p2)
                return FSX_V3_OK
            except OSError:
                return FSX_V3_ERR_INVALID

        def fs_stat(path, out_st):
            p = self._map_path(path)
            if not p.exists():
                return FSX_V3_ERR_NOT_FOUND
            if out_st:
                st = p.stat()
                out_st[0].size = st.st_size
                out_st[0].is_dir = 1 if p.is_dir() else 0
            return FSX_V3_OK

        c.fs.struct_size = ctypes.sizeof(FsxFsApi)
        c.fs.version = 3
        c.fs.open = self._keep(FN_FS_OPEN(fs_open))
        c.fs.read = self._keep(FN_FS_READ(fs_read))
        c.fs.write = self._keep(FN_FS_WRITE(fs_write))
        c.fs.seek = self._keep(FN_FS_SEEK(fs_seek))
        c.fs.close = self._keep(FN_FS_CLOSE(fs_close))
        c.fs.mounted = self._keep(FN_FS_MOUNTED(fs_mounted))
        c.fs.mkdir = self._keep(FN_FS_MKDIR(fs_mkdir))
        c.fs.remove = self._keep(FN_FS_REMOVE(fs_remove))
        c.fs.rename = self._keep(FN_FS_RENAME(fs_rename))
        c.fs.stat = self._keep(FN_FS_STAT(fs_stat))

        # --- INPUT ---
        def in_touch(px, py):
            if px:
                px[0] = self.touch_x
            if py:
                py[0] = self.touch_y
            return self.touch_down

        def in_pop_key(pcode, psub):
            if not self.key_events:
                return 0
            code, sub = self.key_events.pop(0)
            if pcode:
                pcode[0] = code
            if psub:
                psub[0] = sub
            return 1

        def in_enc(eid):
            if 0 <= eid < 5:
                d = self.enc_deltas[eid]
                self.enc_deltas[eid] = 0
                return d
            return 0

        def in_claim(mask):
            self.claimed_encoders = mask
            return mask

        def in_back_mode(m):
            self.back_mode = m
            return m

        def in_passthru(mask):
            return mask

        def in_beep(t):
            self.beeps += 1
            return FSX_V3_OK

        c.input.struct_size = ctypes.sizeof(FsxInputApi)
        c.input.version = 3
        c.input.poll_touch = self._keep(FN_IN_TOUCH(in_touch))
        c.input.pop_key_event = self._keep(FN_IN_POP_KEY(in_pop_key))
        c.input.poll_encoder = self._keep(FN_IN_ENC(in_enc))
        c.input.encoder_claim = self._keep(FN_IN_CLAIM(in_claim))
        c.input.set_back_mode = self._keep(FN_IN_BACK_MODE(in_back_mode))
        c.input.set_key_passthrough = self._keep(FN_IN_PASSTHRU(in_passthru))
        c.input.beep = self._keep(FN_IN_BEEP(in_beep))

        # --- TIME ---
        def time_ticks():
            return (self.mono_us // 10_000) & 0xFFFFFFFF

        def time_delay(t):
            self.advance_ms(max(1, t * 10))

        c.time.struct_size = ctypes.sizeof(FsxTimeApi)
        c.time.version = 3
        c.time.uptime_ticks = self._keep(FN_TIME_U32(time_ticks))
        c.time.delay_ticks = self._keep(FN_TIME_DELAY(time_delay))

        # --- MEM ---
        def mem_regions(out_arr, max_n):
            n = min(max_n, len(self.region_specs))
            for i in range(n):
                b, sz, fl, ca = self.region_specs[i]
                out_arr[i].base = b
                out_arr[i].size = sz
                out_arr[i].flags = fl
                out_arr[i].cache_attribute = ca
            return n

        def mem_lease(reg_idx, nbytes, align, out_lease):
            if reg_idx >= len(self.region_specs):
                return FSX_V3_ERR_INVALID
            _, max_sz, fl, ca = self.region_specs[reg_idx]
            if nbytes == 0 or nbytes > max_sz:
                return FSX_V3_ERR_INVALID
            buf = ctypes.create_string_buffer(nbytes + 64)
            addr = ctypes.addressof(buf)
            aligned = (addr + 63) & ~63
            tok = self.next_lease_token
            self.next_lease_token += 1
            self.leases[tok] = buf
            out_lease[0].token = tok
            out_lease[0].base = aligned
            out_lease[0].size = nbytes
            out_lease[0].flags = fl
            out_lease[0].cache_attribute = ca
            return FSX_V3_OK

        def mem_release(tok):
            if tok not in self.leases:
                return FSX_V3_ERR_INVALID
            del self.leases[tok]
            return FSX_V3_OK

        c.mem.struct_size = ctypes.sizeof(FsxMemApi)
        c.mem.version = 3
        c.mem.regions = self._keep(FN_MEM_REGIONS(mem_regions))
        c.mem.lease = self._keep(FN_MEM_LEASE(mem_lease))
        c.mem.release = self._keep(FN_MEM_RELEASE(mem_release))

        # --- AUDIO ---
        def aud_rate(hz):
            self.sample_rate = hz
            return FSX_V3_OK

        def aud_ring_en(en):
            self.rx_ring_enabled = en
            return FSX_V3_OK

        def aud_rx_read(dst, max_s, out_first, out_irq):
            if not self.rx_ring_enabled or not self.rx_queue:
                return 0
            n = min(max_s, len(self.rx_queue))
            chunk = self.rx_queue[:n]
            del self.rx_queue[:n]
            for i, v in enumerate(chunk):
                dst[i] = v
            if out_first:
                out_first[0] = self.rx_total & 0xFFFFFFFF
            if out_irq:
                out_irq[0] = self.mono_us & 0xFFFFFFFF
            self.rx_total += n
            return n

        c.audio.struct_size = ctypes.sizeof(FsxAudioApi)
        c.audio.version = 3
        c.audio.set_sample_rate = self._keep(FN_AUD_RATE(aud_rate))
        c.audio.rx_ring_enable = self._keep(FN_AUD_RING_EN(aud_ring_en))
        c.audio.rx_read = self._keep(FN_AUD_RX_READ(aud_rx_read))

        # --- RADIO ---
        def rad_ex(out):
            ctypes.memmove(out, ctypes.byref(self.radio), ctypes.sizeof(FsxRadioStateEx))
            return FSX_V3_OK

        def rad_freq(vfo, hz):
            if self.rx_only:
                return FSX_V3_ERR_UNSUPPORTED
            if vfo == 0:
                self.radio.vfo_a_hz = hz
            else:
                self.radio.vfo_b_hz = hz
            return FSX_V3_OK

        def rad_mode(vfo, m):
            if self.rx_only:
                return FSX_V3_ERR_UNSUPPORTED
            self.radio.mode = m
            return FSX_V3_OK

        def rad_filt(hz):
            if self.rx_only:
                return FSX_V3_ERR_UNSUPPORTED
            self.radio.filter_hz = hz
            return FSX_V3_OK

        def rad_pwr(dw):
            if self.rx_only:
                return FSX_V3_ERR_UNSUPPORTED
            self.radio.tx_power_deciwatts = dw
            return FSX_V3_OK

        def rad_split(en, tx_hz):
            if self.rx_only:
                return FSX_V3_ERR_UNSUPPORTED
            self.radio.split_enabled = 1 if en else 0
            self.radio.tx_vfo_hz = tx_hz if en else self.radio.vfo_a_hz
            return FSX_V3_OK

        c.radio.struct_size = ctypes.sizeof(FsxRadioApi)
        c.radio.version = 3
        c.radio.get_state_ex = self._keep(FN_RAD_EX(rad_ex))
        c.radio.set_freq_hz = self._keep(FN_RAD_FREQ(rad_freq))
        c.radio.set_mode = self._keep(FN_RAD_MODE(rad_mode))
        c.radio.set_filter_hz = self._keep(FN_RAD_FILT(rad_filt))
        c.radio.set_tx_power_dw = self._keep(FN_RAD_PWR(rad_pwr))
        c.radio.set_split_hz = self._keep(FN_RAD_SPLIT(rad_split))

        # --- SYS ---
        def sys_lang():
            return self.lang

        def sys_plat():
            return FSX_V3_PLATFORM_VERSION

        def sys_exit_req():
            return 0

        c.sys.struct_size = ctypes.sizeof(FsxSysApi)
        c.sys.version = 3
        c.sys.lang = self._keep(FN_SYS_U32(sys_lang))
        c.sys.platform_version = self._keep(FN_SYS_U32(sys_plat))
        c.sys.exit_requested = self._keep(FN_SYS_U32(sys_exit_req))
        c.sys.capabilities = c.capabilities & 0xFFFFFFFF

        # --- TX ---
        def tx_avail():
            return 0 if self.rx_only else 1

        def tx_start(params, out_tok):
            if self.rx_only:
                return FSX_V3_ERR_UNSUPPORTED
            if self.tx_state != FSX_V3_TX_IDLE:
                return FSX_V3_ERR_BUSY
            self.tx_state = FSX_V3_TX_KEYED
            self.tx_fault = FSX_V3_TX_FAULT_NONE
            self.radio.is_tx = 1
            self.radio.po_meter_valid = 1
            self.radio.po_meter_raw = 140
            self.tx_pcm = []
            self.tx_start_count += 1
            self.last_tx_target_utc_us = params.contents.target_utc_us if params else 0
            if out_tok:
                out_tok[0] = self.tx_start_count
            return FSX_V3_OK

        def tx_space():
            return 4096 if self.tx_state == FSX_V3_TX_KEYED else 0

        def tx_write(pcm, count):
            if self.tx_state != FSX_V3_TX_KEYED:
                return 0
            for i in range(count):
                self.tx_pcm.append(pcm[i])
            return count

        def tx_end():
            if self.tx_state == FSX_V3_TX_KEYED:
                self.tx_state = FSX_V3_TX_DRAINING
                self.tx_end_time_ms = (self.mono_us // 1000) + 40
            return FSX_V3_OK

        def tx_abort():
            self.tx_state = FSX_V3_TX_IDLE
            self.radio.is_tx = 0
            self.radio.po_meter_raw = 0

        def tx_state_fn():
            return self.tx_state

        def tx_fault_fn():
            return self.tx_fault

        def tx_clear_fault():
            if self.tx_state == FSX_V3_TX_FAULT:
                self.tx_state = FSX_V3_TX_IDLE
                self.tx_fault = FSX_V3_TX_FAULT_NONE
                self.radio.is_tx = 0
            return FSX_V3_OK

        c.tx.struct_size = ctypes.sizeof(FsxTxApi)
        c.tx.version = 0 if self.rx_only else 4
        c.tx.available = self._keep(FN_TX_I32(tx_avail))
        c.tx.start = self._keep(FN_TX_START(tx_start))
        c.tx.space = self._keep(FN_TX_SPACE(tx_space))
        c.tx.write = self._keep(FN_TX_WRITE(tx_write))
        c.tx.end = self._keep(FN_TX_I32(tx_end))
        c.tx.abort = self._keep(FN_TX_ABORT(tx_abort))
        c.tx.state = self._keep(FN_TX_I32(tx_state_fn))
        c.tx.fault_reason = self._keep(FN_TX_I32(tx_fault_fn))
        c.tx.clear_fault = self._keep(FN_TX_I32(tx_clear_fault))

        # --- UTC ---
        def utc_now_ms():
            return (self.mono_us // 1000) & 0xFFFFFFFF

        def utc_now_us():
            return self.mono_us & 0xFFFFFFFF

        def utc_sync(out):
            out[0].utc_us = self.utc_us
            out[0].mono_us = self.mono_us & 0xFFFFFFFF
            out[0].drift_ppb = 0
            out[0].source = self.utc_source
            out[0].locked = 0
            return FSX_V3_OK

        def utc_adj(delta_ms):
            self.utc_us += int(delta_ms) * 1000
            self.utc_source = 2
            return FSX_V3_OK

        c.utc.struct_size = ctypes.sizeof(FsxUtcApi)
        c.utc.version = 3
        c.utc.now_ms = self._keep(FN_UTC_U32(utc_now_ms))
        c.utc.now_us = self._keep(FN_UTC_U32(utc_now_us))
        c.utc.get_utc_sync = self._keep(FN_UTC_SYNC(utc_sync))
        c.utc.adjust_utc_ms = self._keep(FN_UTC_ADJ(utc_adj))

        return c

    def advance_ms(self, ms: int) -> None:
        self.mono_us += ms * 1000
        self.utc_us += ms * 1000
        if self.tx_state == FSX_V3_TX_DRAINING and (self.mono_us // 1000) >= self.tx_end_time_ms:
            self.tx_state = FSX_V3_TX_IDLE
            self.radio.is_tx = 0
            self.radio.po_meter_raw = 0

    def inject_tx_fault(self, reason: int) -> None:
        self.tx_state = FSX_V3_TX_FAULT
        self.tx_fault = reason
        self.radio.is_tx = 0
        self.radio.po_meter_raw = 0

    def save_png(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        self.img.save(path)


class SimApp:
    def __init__(self, dll_path: Path, host: MockFsxV3Host) -> None:
        self.host = host
        self.dll = ctypes.CDLL(str(dll_path))
        self._bind()
        rc = self.dll.ft8_sim_init(ctypes.byref(host.ctx))
        assert rc == 0, f"ft8_sim_init failed: {rc}"

    def _bind(self) -> None:
        d = self.dll
        d.ft8_sim_init.argtypes = [ctypes.POINTER(FsxV3Ctx)]
        d.ft8_sim_init.restype = ctypes.c_int
        d.ft8_sim_step.argtypes = []
        d.ft8_sim_draw.argtypes = [ctypes.c_uint32]
        d.ft8_sim_shutdown.argtypes = []
        d.ft8_sim_set_lang.argtypes = [ctypes.c_uint32]
        d.ft8_sim_decode_count.argtypes = [ctypes.c_int]
        d.ft8_sim_decode_count.restype = ctypes.c_uint
        d.ft8_sim_decode_row.argtypes = [
            ctypes.c_int, ctypes.c_uint, ctypes.c_char_p, ctypes.c_size_t,
            ctypes.POINTER(ctypes.c_int), ctypes.POINTER(ctypes.c_uint),
        ]
        d.ft8_sim_decode_row.restype = ctypes.c_int
        d.ft8_sim_inject_rx.argtypes = [ctypes.c_char_p, ctypes.c_int, ctypes.c_uint, ctypes.c_int]
        d.ft8_sim_running.restype = ctypes.c_int
        d.ft8_sim_mode.restype = ctypes.c_int
        d.ft8_sim_cur_page.restype = ctypes.c_int
        d.ft8_sim_tx_phase.restype = ctypes.c_int
        d.ft8_sim_auto_state.restype = ctypes.c_int
        d.ft8_sim_full_enabled.restype = ctypes.c_int
        d.ft8_sim_full_count.restype = ctypes.c_int
        d.ft8_sim_full_done.restype = ctypes.c_int
        d.ft8_sim_deep_enabled.restype = ctypes.c_int
        d.ft8_sim_deep_avail.restype = ctypes.c_int
        d.ft8_sim_band_popup.restype = ctypes.c_int
        d.ft8_sim_popup_id.restype = ctypes.c_int
        d.ft8_sim_kb_target.restype = ctypes.c_int
        d.ft8_sim_log_count.restype = ctypes.c_int
        d.ft8_sim_worked_check.argtypes = [ctypes.c_char_p, ctypes.c_uint64]
        d.ft8_sim_worked_check.restype = ctypes.c_int
        d.ft8_sim_split_seen.restype = ctypes.c_int
        d.ft8_sim_split_active.restype = ctypes.c_int
        d.ft8_sim_rx_hz.restype = ctypes.c_uint
        d.ft8_sim_tx_hz.restype = ctypes.c_uint
        d.ft8_sim_filter_hz.restype = ctypes.c_uint
        d.ft8_sim_sample_rate.restype = ctypes.c_uint
        d.ft8_sim_decode_runs.restype = ctypes.c_uint32
        d.ft8_sim_utc_ms.restype = ctypes.c_uint64
        d.ft8_sim_tx_capture_count.restype = ctypes.c_size_t
        d.ft8_sim_tx_capture_ptr.restype = ctypes.POINTER(ctypes.c_int16)
        d.ft8_sim_dx_call.restype = ctypes.c_char_p
        d.ft8_sim_my_call.restype = ctypes.c_char_p
        d.ft8_sim_tx_text.restype = ctypes.c_char_p
        d.ft8_sim_toast_msg.restype = ctypes.c_char_p
        d.ft8_sim_set_deep.argtypes = [ctypes.c_int]
        d.ft8_sim_set_my_call.argtypes = [ctypes.c_char_p]
        d.ft8_sim_set_js8_text.argtypes = [ctypes.c_char_p]
        d.ft8_sim_arm_tx.argtypes = [ctypes.c_uint]
        d.ft8_sim_halt_tx.argtypes = []

    def step(self, ms: int = 20) -> None:
        self.host.advance_ms(ms)
        self.dll.ft8_sim_step()

    def tap(self, x: int, y: int) -> None:
        self.host.touch_x = x
        self.host.touch_y = y
        self.host.touch_down = 1
        self.step(20)
        self.host.touch_down = 0
        self.step(20)

    def press_key(self, code: int, sub: int = FSX_V3_KEY_PRESS) -> None:
        self.host.key_events.append((code, sub))
        self.step(20)

    def turn_enc(self, enc_id: int, delta: int) -> None:
        self.host.enc_deltas[enc_id] += delta
        self.step(20)

    def feed_slot_and_decode(self, pcm_8k: list[int], period_ms: int) -> list[tuple[str, int, int]]:
        # Align cleanly to next slot boundary
        utc_ms = self.dll.ft8_sim_utc_ms()
        rem = period_ms - (utc_ms % period_ms)
        if rem > 0 and rem < period_ms:
            self.step(int(rem))
        self.step(5)
        before_runs = self.dll.ft8_sim_decode_runs()
        # Push PCM in 100 ms chunks (800 samples @ 8 kHz)
        pos = 0
        while pos < len(pcm_8k):
            chunk = pcm_8k[pos : pos + 800]
            pos += len(chunk)
            self.host.rx_queue.extend(chunk)
            self.step(max(10, len(chunk) // 8))
        # Advance past slot end to trigger decode if not already triggered
        for _ in range(40):
            if self.dll.ft8_sim_decode_runs() > before_runs:
                break
            self.step(100)
        assert self.dll.ft8_sim_decode_runs() > before_runs, "Decode did not run!"
        self.step(20)
        results: list[tuple[str, int, int]] = []
        for col in (0, 1):
            cnt = self.dll.ft8_sim_decode_count(col)
            for i in range(cnt):
                buf = ctypes.create_string_buffer(128)
                snr = ctypes.c_int()
                hz = ctypes.c_uint()
                if self.dll.ft8_sim_decode_row(col, i, buf, len(buf), ctypes.byref(snr), ctypes.byref(hz)) == 0:
                    results.append((buf.value.decode("ascii", errors="replace"), snr.value, hz.value))
        return results

    def capture_tx(self, sel: int, period_ms: int, max_ms: int = 35000) -> list[int]:
        self.dll.ft8_sim_arm_tx(sel)
        before_starts = self.host.tx_start_count
        elapsed = 0
        while elapsed < max_ms:
            self.step(20)
            elapsed += 20
            if self.host.tx_start_count > before_starts and self.dll.ft8_sim_tx_phase() == 0:
                break
        assert self.host.tx_start_count > before_starts, "TX never started!"
        assert self.dll.ft8_sim_tx_phase() == 0, f"TX did not finish cleanly (phase={self.dll.ft8_sim_tx_phase()})"
        return list(self.host.tx_pcm)

    def render_shot(self, path: Path, lang: int | None = None) -> None:
        if lang is not None:
            self.host.lang = lang
            self.dll.ft8_sim_set_lang(lang)
        self.dll.ft8_sim_draw(FAKE_FB_SENTINEL)
        self.host.save_png(path)

    def close(self) -> None:
        self.dll.ft8_sim_shutdown()
        assert len(self.host.leases) == 0, f"Memory leases leaked: {self.host.leases.keys()}"
        assert len(self.host.open_files) == 0, f"File handles leaked: {self.host.open_files.keys()}"
        assert self.host.max_concurrent_files <= 1, f"Single-open FS violated: max={self.host.max_concurrent_files}"
        assert self.host.zero_color_writes == 0, f"Chroma-key 0x0000 writes detected: {self.host.zero_color_writes}"
        unload_dll(self.dll)


def load_wav_8k(path: Path) -> list[int]:
    with wave.open(str(path), "rb") as wf:
        rate = wf.getframerate()
        raw = wf.readframes(wf.getnframes())
    src = list(struct.unpack(f"<{len(raw) // 2}h", raw))
    if rate == 8000:
        return src
    out_len = (len(src) * 8000) // rate
    out = [0] * out_len
    for i in range(out_len):
        pos = (i * rate) / 8000.0
        idx = int(pos)
        frac = pos - idx
        s0 = src[idx]
        s1 = src[idx + 1] if idx + 1 < len(src) else s0
        out[i] = int(s0 + (s1 - s0) * frac + 0.5)
    return out


def test_1_containers(out_dir: Path) -> None:
    sys.path.insert(0, str(APP_DIR))
    from build_ft8_v3 import REQUIRED_CAPS, verify_fxv3_container

    icons = []
    for name in ("FT8.ftx1app", "FT4.ftx1app", "JS8.ftx1app"):
        p = out_dir / name
        assert p.exists(), f"Missing {p}"
        info = verify_fxv3_container(p, REQUIRED_CAPS)
        blob = p.read_bytes()
        icon_off = struct.unpack_from("<I", blob, 48)[0]
        icons.append(blob[icon_off : icon_off + 12304])
        print(f"    {name}: file={info['file_size']}B code={info['code_size']}B bss={info['bss_size']}B B0={info['b0_footprint']}B caps={info['capabilities']}")
    assert len({bytes(ic) for ic in icons}) == 3, "FT8/FT4/JS8 icons must be distinct!"
    print("[1/7] FXV3 container audit PASSED (FT8, FT4, JS8)")


def test_2_ft8_real_wav(sim_dir: Path, shot_dir: Path) -> None:
    assert TEST_WAV.exists(), f"Missing reference WAV: {TEST_WAV}"
    pcm_8k = load_wav_8k(TEST_WAV)
    with tempfile.TemporaryDirectory(prefix="ft8_v3_t2_") as td:
        sd = Path(td) / "sd"
        host = MockFsxV3Host(sd, lang=FSX_V3_LANG_EN, render_fb=True)
        app = SimApp(sim_dir / "ft8_v3_sim.dll", host)
        try:
            assert app.dll.ft8_sim_sample_rate() == 8000
            assert app.dll.ft8_sim_filter_hz() == 3000
            assert app.dll.ft8_sim_deep_avail() == 1
            assert app.dll.ft8_sim_deep_enabled() == 1
            rows = app.feed_slot_and_decode(pcm_8k, 15000)
            decoded = {txt for txt, _, _ in rows}
            missing = EXPECTED_FT8_WAV_MESSAGES - decoded
            assert not missing, f"FT8 deep decode missed messages: {missing} (got {decoded})"
            app.render_shot(shot_dir / "ft8_operate_en.png", FSX_V3_LANG_EN)
            app.render_shot(shot_dir / "ft8_operate_zh.png", FSX_V3_LANG_ZH)
            print(f"[2/7] FT8 real WAV deep decode PASSED ({len(decoded)} messages, all 8/8 expected found)")
        finally:
            app.close()


def test_3_ft8_loopback_auto_adif(sim_dir: Path, shot_dir: Path) -> None:
    with tempfile.TemporaryDirectory(prefix="ft8_v3_t3_") as td:
        sd = Path(td) / "sd"
        host = MockFsxV3Host(sd, lang=FSX_V3_LANG_EN, render_fb=True)
        app = SimApp(sim_dir / "ft8_v3_sim.dll", host)
        try:
            # Tap waterfall near ~800 Hz to verify tap-to-tune + Fake-It Split
            app.tap(82 + int((800 - 200) * 708 / 2800), 100)
            assert abs(app.dll.ft8_sim_tx_hz() - 800) <= 25, f"Waterfall tap failed: tx_hz={app.dll.ft8_sim_tx_hz()}"

            # Capture CQ TX (Tx6 = 5) -> Fake-It Split MUST engage and restore cleanly!
            tx_pcm = app.capture_tx(5, 15000)
            assert len(tx_pcm) == 160 + 79 * 1280, f"Unexpected FT8 TX PCM length: {len(tx_pcm)}"
            assert app.dll.ft8_sim_split_seen() == 1, "Fake-It Split did not engage at 800 Hz!"
            assert app.dll.ft8_sim_split_active() == 0, "Fake-It Split was not restored after TX!"

            # Regression check (P1 #4): verify GFSK symbol-0 boundary clamp (no tone-0 droop at start of Costas sym0=3)
            # and BT=2.0 sharpness across sym0(3)->sym1(1) boundary using local quadrature frequency estimation.
            def est_freq_hz(samples: list[int], start: int, length: int, f_ref: float) -> float:
                # Complex downmix around f_ref, then mean phase step over window
                c_prev = None
                acc_re = 0.0
                acc_im = 0.0
                for k in range(length):
                    x = float(samples[start + k])
                    ang = -2.0 * math.pi * f_ref * k / 8000.0
                    re = x * math.cos(ang)
                    im = x * math.sin(ang)
                    # Simple 16-sample boxcar I/Q to suppress 2*f_ref image
                    if k == 0:
                        buf = []
                    buf.append((re, im))
                    if len(buf) >= 16:
                        sre = sum(p[0] for p in buf[-16:])
                        sim = sum(p[1] for p in buf[-16:])
                        if c_prev is not None:
                            acc_re += sre * c_prev[0] + sim * c_prev[1]
                            acc_im += sim * c_prev[0] - sre * c_prev[1]
                        c_prev = (sre, sim)
                return f_ref + math.atan2(acc_im, acc_re) * 8000.0 / (2.0 * math.pi)

            f_sym0_mid = est_freq_hz(tx_pcm, 160 + 512, 256, 1750.0)
            f_sym0_beg = est_freq_hz(tx_pcm, 160 + 64, 256, 1750.0)
            f_sym1_mid = est_freq_hz(tx_pcm, 160 + 1280 + 512, 256, 1750.0)
            f_sym1_early = est_freq_hz(tx_pcm, 160 + 1280 + 280, 192, 1750.0)
            assert abs(f_sym0_beg - f_sym0_mid) < 1.5, (
                f"GFSK sym0 start drooped (clamp bug): beg={f_sym0_beg:.2f}Hz mid={f_sym0_mid:.2f}Hz"
            )
            assert abs((f_sym0_mid - f_sym1_mid) - 12.5) < 1.5, (
                f"Unexpected Costas sym0->sym1 spacing: {f_sym0_mid - f_sym1_mid:.2f}Hz"
            )
            assert abs(f_sym1_early - f_sym1_mid) < 1.2, (
                f"GFSK BT=2.0 transition too slow (halved BT bug?): early={f_sym1_early:.2f}Hz mid={f_sym1_mid:.2f}Hz"
            )

            # Feed TX audio back into RX (with 0.5s lead) -> verify deep decode recovers our CQ!
            rx_pcm = [0] * 4000 + tx_pcm + [0] * 14000
            rows = app.feed_slot_and_decode(rx_pcm, 15000)
            assert any("CQ BG5XYZ PM01" in txt for txt, _, _ in rows), f"FT8 TX->RX loopback failed: {rows}"

            # Exercise Auto QSO + Full Auto + independent ADIF logbook
            app.dll.ft8_sim_inject_rx(b"CQ JA1TEST PM95", -6, 1500, 1)
            app.tap(332, 456)  # SoftBar TX MSG -> PAGE_TX
            assert app.dll.ft8_sim_cur_page() == 2
            app.render_shot(shot_dir / "ft8_tx_en.png", FSX_V3_LANG_EN)
            app.render_shot(shot_dir / "ft8_tx_zh.png", FSX_V3_LANG_ZH)
            app.tap(630, 148)  # START FULL AUTO -> immediately picks JA1TEST from candidate queue!
            assert app.dll.ft8_sim_full_enabled() == 1
            assert app.dll.ft8_sim_dx_call() == b"JA1TEST", f"Expected JA1TEST, got {app.dll.ft8_sim_dx_call()}"
            app.dll.ft8_sim_inject_rx(b"BG5XYZ JA1TEST R-09", -5, 1500, 1)
            app.dll.ft8_sim_inject_rx(b"BG5XYZ JA1TEST RR73", -4, 1500, 1)
            assert app.dll.ft8_sim_log_count() >= 1, "QSO was not logged to ADIF!"
            assert app.dll.ft8_sim_worked_check(b"JA1TEST", 14_074_000) == 1
            adif_file = sd / "FTX-1" / "APP" / "DATA" / "ft8" / "ft8_log.adi"
            assert adif_file.exists() and "JA1TEST" in adif_file.read_text(encoding="ascii")

            # Visit LOG page and render screenshot
            app.tap(72, 456)  # BACK -> OPERATE
            app.tap(462, 456)  # LOG
            assert app.dll.ft8_sim_cur_page() == 3
            app.render_shot(shot_dir / "ft8_log_en.png", FSX_V3_LANG_EN)
            print("[3/7] FT8 Fake-It Split TX->RX deep loopback + Full Auto + ADIF PASSED")
        finally:
            app.close()


def test_4_ft4_deep_multisignal(sim_dir: Path, shot_dir: Path) -> None:
    with tempfile.TemporaryDirectory(prefix="ft4_v3_t4_") as td:
        sd = Path(td) / "sd"
        host = MockFsxV3Host(sd, lang=FSX_V3_LANG_EN, render_fb=True)
        host.radio.vfo_a_hz = 14_080_000
        app = SimApp(sim_dir / "ft4_v3_sim.dll", host)
        try:
            assert app.dll.ft8_sim_mode() == 1
            assert app.dll.ft8_sim_deep_avail() == 1
            assert app.dll.ft8_sim_deep_enabled() == 1

            # Verify TopBar Mode+Band pill on FT4 opens on valid band (not hidden idx 0)
            app.tap(460, 20)
            assert app.dll.ft8_sim_band_popup() == 1
            app.press_key(FT8_KEY_SUB_DIAL)  # confirm current 20m FT4 band
            assert app.dll.ft8_sim_band_popup() == 0
            assert host.radio.vfo_a_hz == 14_080_000

            # Enable PERF LOG via SETTING page to verify FT4 fast-deep metrics (Pass-0 skipped, cand_limit, subs)
            app.tap(592, 456)  # SETTING
            app.tap(690, 398)  # PERF LOG: ON
            app.tap(72, 456)   # BACK -> OPERATE

            # Toggle to slot B (tests 7.5s half-slot boundary) and generate strong FT4 signal at 1500 Hz
            app.tap(490, 400)  # SLOT button -> B
            pcm1 = app.capture_tx(5, 7500)  # CQ BG5XYZ PM01 at 1500 Hz
            assert len(pcm1) == 160 + 105 * 384, f"Unexpected FT4 TX length: {len(pcm1)}"

            # Generate a second FT4 signal (different callsign, 1545 Hz, -10 dB weaker) to exercise FT4 deep subtraction!
            app.dll.ft8_sim_set_my_call(b"JA1FTR")
            app.tap(82 + int((1545 - 200) * 708 / 2800), 100)
            pcm2 = app.capture_tx(5, 7500)
            app.dll.ft8_sim_set_my_call(b"BG5XYZ")

            # Mix both FT4 signals (strong + weak adjacent) into one 7.5s slot (60,000 samples @ 8 kHz)
            lead = 3600
            n = min(len(pcm1), len(pcm2))
            mixed = [0] * (7500 * 8)
            for i in range(n):
                s = int(pcm1[i] * 0.65 + pcm2[i] * 0.22)
                mixed[lead + i] = max(-32767, min(32767, s))

            rows = app.feed_slot_and_decode(mixed, 7500)
            texts = [txt for txt, _, _ in rows]
            assert any("CQ BG5XYZ PM01" in t for t in texts), f"FT4 strong signal missed: {texts}"
            assert any("CQ JA1FTR PM01" in t for t in texts), f"FT4 weak adjacent deep-sub signal missed: {texts}"

            # Audit FT4 fast-deep perf CSV: deep=1, quick_n=0 (Pass-0 skipped!), cands_p1<=144, subs_n>=1
            perf_csv = sd / "FTX-1" / "APP" / "DATA" / "ft4" / "ft4_perf.csv"
            assert perf_csv.exists(), "FT4 perf CSV was not written!"
            lines = [ln.strip() for ln in perf_csv.read_text(encoding="ascii").splitlines() if ln.strip()]
            assert len(lines) >= 2, f"Expected FT4 perf CSV rows, got: {lines}"
            hdr = lines[0].split(",")
            rec = dict(zip(hdr, lines[-1].split(",")))
            assert rec["mode"] == "FT4" and rec["deep"] == "1", f"Bad FT4 perf row: {rec}"
            assert int(rec["quick_n"]) == 0, f"FT4 deep mode did not skip Pass-0: {rec}"
            assert int(rec["cp1"]) <= 144, f"FT4 cand_limit exceeded: {rec}"
            assert int(rec["subs_n"]) >= 1, f"FT4 NEON subtraction did not run: {rec}"

            app.render_shot(shot_dir / "ft4_operate_en.png", FSX_V3_LANG_EN)
            assert (sd / "FTX-1" / "APP" / "DATA" / "ft4" / "config.bin").exists()
            assert not (sd / "FTX-1" / "APP" / "DATA" / "ft8").exists()
            print(f"[4/7] FT4 fast-deep multi-signal NEON decode PASSED ({texts}, cp1={rec['cp1']}, subs={rec['subs_n']}, quick_n={rec['quick_n']})")
        finally:
            app.close()


def test_5_js8_deep_and_continuation(sim_dir: Path, shot_dir: Path) -> None:
    with tempfile.TemporaryDirectory(prefix="js8_v3_t5_") as td:
        sd = Path(td) / "sd"
        jsc_dst = sd / "FTX-1" / "APP" / "DATA" / "js8" / "JSC"
        if PREBUILT_JSC.exists():
            shutil.copytree(PREBUILT_JSC, jsc_dst)
        host = MockFsxV3Host(sd, lang=FSX_V3_LANG_ZH, render_fb=True)
        host.radio.vfo_a_hz = 14_078_000
        app = SimApp(sim_dir / "js8_v3_sim.dll", host)
        try:
            assert app.dll.ft8_sim_mode() == 2
            assert app.dll.ft8_sim_deep_avail() == 1
            assert app.dll.ft8_sim_deep_enabled() == 1

            # Enable PERF LOG via SETTING page to verify JS8 fast-deep metrics
            app.tap(592, 456)  # SETTING
            app.tap(690, 398)  # PERF LOG: ON
            app.tap(72, 456)   # BACK -> OPERATE

            # Go to TX page, open soft keyboard, enter "HELLO" via touch taps
            app.tap(332, 456)  # TX MSG
            assert app.dll.ft8_sim_cur_page() == 2
            app.tap(120, 100)  # JS8 TEXT button -> opens soft keyboard
            assert app.dll.ft8_sim_kb_target() != 0
            app.render_shot(shot_dir / "js8_keyboard_en.png", FSX_V3_LANG_EN)
            app.tap(38 + 296 + 60, 98 + 268 + 20)  # CLEAR
            kb_rows = ("1234567890", "QWERTYUIOP", "ASDFGHJKL/", "ZXCVBNM -+")
            for ch in "HELLO":
                for r, row_s in enumerate(kb_rows):
                    if ch in row_s:
                        c = row_s.index(ch)
                        app.tap(38 + 16 + c * 70 + 32, 98 + 86 + r * 44 + 19)
                        break
            app.tap(38 + 576 + 60, 98 + 268 + 20)  # OK
            assert app.dll.ft8_sim_kb_target() == 0

            # Capture JS8 TX (15s slot, 79 symbols) and loop back through JS8 deep decoder!
            js8_pcm1 = app.capture_tx(6, 15000)
            assert len(js8_pcm1) == 160 + 79 * 1280, f"Unexpected JS8 TX PCM length: {len(js8_pcm1)}"

            # Capture a second weaker adjacent JS8 signal ("WORLD" at 1550 Hz) to prove JS8 deep subtraction!
            app.tap(72, 456)  # BACK -> OPERATE
            app.tap(82 + int((1550 - 200) * 708 / 2800), 100)
            app.dll.ft8_sim_set_js8_text(b"WORLD")
            js8_pcm2 = app.capture_tx(6, 15000)
            lead = 3840
            n = min(len(js8_pcm1), len(js8_pcm2))
            rx_pcm = [0] * (15000 * 8)
            for i in range(n):
                s = int(js8_pcm1[i] * 0.65 + js8_pcm2[i] * 0.25)
                rx_pcm[lead + i] = max(-32767, min(32767, s))
            rows = app.feed_slot_and_decode(rx_pcm, 15000)
            texts = [txt for txt, _, _ in rows]
            assert any("HELLO" in t for t in texts), f"JS8 strong signal missed: {texts}"
            assert any("WORLD" in t for t in texts), f"JS8 weak adjacent deep-sub signal missed: {texts}"

            # Capture ZH screenshot on OPERATE with decoded JS8 rows
            app.render_shot(shot_dir / "js8_operate_zh.png", FSX_V3_LANG_ZH)

            # Verify multi-frame continuation (16 chars -> 2 frames across consecutive slots) + HALT TX while KB open
            app.dll.ft8_sim_set_js8_text(b"1234567890123456")
            app.dll.ft8_sim_arm_tx(6)
            before = host.tx_start_count
            for _ in range(1800):
                app.step(20)
                if host.tx_start_count >= before + 2 and app.dll.ft8_sim_tx_phase() == 0:
                    break
            assert host.tx_start_count >= before + 2, f"JS8 2-frame continuation failed: starts={host.tx_start_count - before}"

            # HALT TX while soft keyboard is open
            app.dll.ft8_sim_arm_tx(6)
            app.tap(332, 456)  # TX page
            app.tap(120, 100)  # Open KB while armed
            assert app.dll.ft8_sim_kb_target() != 0 and app.dll.ft8_sim_tx_phase() == 1
            app.tap(725, 456)  # HALT TX dock slot 5
            assert app.dll.ft8_sim_tx_phase() == 0, "HALT TX was blocked by keyboard!"

            # Audit JS8 fast-deep perf CSV: deep=1, quick_n=0 (Pass-0 skipped!), cands_p1<=140, subs_n>=1
            perf_csv = sd / "FTX-1" / "APP" / "DATA" / "js8" / "js8_perf.csv"
            assert perf_csv.exists(), "JS8 perf CSV was not written!"
            lines = [ln.strip() for ln in perf_csv.read_text(encoding="ascii").splitlines() if ln.strip()]
            assert len(lines) >= 2, f"Expected JS8 perf CSV rows, got: {lines}"
            hdr = lines[0].split(",")
            rec = dict(zip(hdr, lines[-1].split(",")))
            assert rec["mode"] == "JS8" and rec["deep"] == "1", f"Bad JS8 perf row: {rec}"
            assert int(rec["quick_n"]) == 0, f"JS8 deep mode did not skip Pass-0: {rec}"
            assert int(rec["cp1"]) <= 140, f"JS8 cand_limit exceeded: {rec}"
            assert int(rec["subs_n"]) >= 1, f"JS8 NEON subtraction did not run: {rec}"

            # Save config via SETTING page -> verify independent APP/DATA/js8/config.bin
            app.press_key(FT8_KEY_BACK)  # close KB
            app.press_key(FT8_KEY_BACK)  # back to OPERATE
            app.tap(592, 456)  # SETTING
            app.tap(592, 456)  # SAVE CFG
            assert (sd / "FTX-1" / "APP" / "DATA" / "js8" / "config.bin").exists()
            print(f"[5/7] JS8 Normal fast-deep NEON decode + JSC + 2-frame continuation PASSED ({texts}, cp1={rec['cp1']}, subs={rec['subs_n']}, quick_n={rec['quick_n']})")
        finally:
            app.close()


def test_6_ui_popups_fault_degradation(sim_dir: Path, shot_dir: Path) -> None:
    # Part A: Full capabilities (popups, encoders, settings, SWR fault recovery, BACK unwind)
    with tempfile.TemporaryDirectory(prefix="ft8_v3_t6a_") as td:
        sd = Path(td) / "sd"
        host = MockFsxV3Host(sd, lang=FSX_V3_LANG_ZH, render_fb=True)
        app = SimApp(sim_dir / "ft8_v3_sim.dll", host)
        try:
            # TopBar Radio popup -> change IF width & TX power
            app.tap(140, 20)
            assert app.dll.ft8_sim_popup_id() == 1
            app.render_shot(shot_dir / "ft8_popup_radio_zh.png", FSX_V3_LANG_ZH)
            app.tap(76 + 502 + 40, 64 + 138 + 20)  # + PWR (5W -> 6W)
            assert host.radio.tx_power_deciwatts == 60
            app.press_key(FT8_KEY_BACK)
            assert app.dll.ft8_sim_popup_id() == 0

            # TopBar UTC Clock popup -> +100ms sync
            utc_before = app.dll.ft8_sim_utc_ms()
            app.tap(730, 20)
            assert app.dll.ft8_sim_popup_id() == 2
            app.render_shot(shot_dir / "ft8_popup_clock_zh.png", FSX_V3_LANG_ZH)
            app.tap(110 + 300 + 80, 92 + 150 + 20)  # +100 ms
            assert app.dll.ft8_sim_utc_ms() >= utc_before + 90
            app.press_key(FT8_KEY_BACK)
            assert app.dll.ft8_sim_popup_id() == 0

            # BAND key -> Quick Band popup -> starts at current band (20m), SUB_DIAL +1 -> 17m (18.100 MHz)
            app.press_key(FT8_KEY_BAND)
            assert app.dll.ft8_sim_band_popup() == 1
            app.render_shot(shot_dir / "ft8_popup_band_zh.png", FSX_V3_LANG_ZH)
            app.turn_enc(FT8_ENC_SUB_DIAL, 1)  # 20m -> 17m (18.100 MHz)
            app.press_key(FT8_KEY_SUB_DIAL)    # confirm QSY
            assert app.dll.ft8_sim_band_popup() == 0
            assert host.radio.vfo_a_hz == 18_100_000, f"BAND QSY failed: {host.radio.vfo_a_hz}"

            # SETTING page screenshot + dirty-driven redraw check (no 10 Hz static redraw)
            app.tap(592, 456)  # SETTING
            assert app.dll.ft8_sim_cur_page() == 4
            app.render_shot(shot_dir / "ft8_setting_zh.png", FSX_V3_LANG_ZH)
            # Advance 200ms within same UTC second on static SETTING page -> 0 redundant presents
            host.utc_us = (host.utc_us // 1_000_000) * 1_000_000 + 100_000
            app.step(20)
            presents_before = host.presents
            for _ in range(10):
                app.step(20)
            assert host.presents == presents_before, (
                f"Static SETTING page redrew unexpectedly ({host.presents - presents_before} times in 200ms)!"
            )

            # Keyboard SoftBar protection: slot 1..4 must not close KB; slot 0 (BACK) closes KB
            app.tap(100, 96)  # MY CALL -> open KB
            assert app.dll.ft8_sim_kb_target() != 0
            app.tap(332, 456)  # SoftBar slot 2 while KB open -> must NOT dismiss KB
            assert app.dll.ft8_sim_kb_target() != 0, "SoftBar slot 2 accidentally dismissed keyboard!"
            app.tap(72, 456)   # SoftBar slot 0 (BACK) -> cleanly closes KB
            assert app.dll.ft8_sim_kb_target() == 0, "SoftBar BACK did not close keyboard!"

            # TX follow (tx_hold == 0) on row select & waterfall RX 3000 / TX 2800 split
            app.press_key(FT8_KEY_BACK)  # back to OPERATE
            app.tap(82 + int((2900 - 200) * 708 / 2800), 100)  # tap ~2900 Hz
            assert app.dll.ft8_sim_tx_hz() == 2800, f"TX offset must clamp to 2800 Hz, got {app.dll.ft8_sim_tx_hz()}"
            app.dll.ft8_sim_inject_rx(b"CQ W1AW FN31", -8, 1234, 0)
            app.tap(200, 225)  # tap row 1 in col 0 (row 0 is slot separator) -> TX follow syncs to 1234 Hz
            assert app.dll.ft8_sim_tx_hz() == 1234, f"TX follow failed on row select: tx_hz={app.dll.ft8_sim_tx_hz()}"
            app.tap(725, 456)  # HALT TX

            # Emergency HALT TX during RX gap with modal open stops Full Auto
            app.tap(332, 456)  # TX page
            app.tap(630, 148)  # START FULL AUTO
            assert app.dll.ft8_sim_full_enabled() == 1
            app.tap(140, 20)   # open Radio popup while Full Auto active
            assert app.dll.ft8_sim_popup_id() == 1
            app.tap(725, 456)  # HALT TX dock slot 5 -> must stop Full Auto even behind popup!
            assert app.dll.ft8_sim_full_enabled() == 0, "HALT TX behind modal failed to stop Full Auto!"
            app.press_key(FT8_KEY_BACK)  # close popup
            app.press_key(FT8_KEY_BACK)  # back to OPERATE

            # TX hardware UTC scheduling + FT8_POPUP_RADIO TX gating + SWR fault recovery
            app.dll.ft8_sim_arm_tx(5)
            assert app.dll.ft8_sim_tx_phase() != 0, "TX did not arm!"

            # Attempt to change mode/filter via Radio popup while TX armed/active -> must be blocked
            mode_before = host.radio.mode
            filt_before = host.radio.filter_hz
            app.tap(140, 20)  # open Radio popup while TX armed
            assert app.dll.ft8_sim_popup_id() == 1
            app.tap(76 + 20 + 3 * 102 + 20, 64 + 64 + 20)   # LSB mode button
            app.tap(76 + 20 + 20, 64 + 214 + 20)            # 500Hz filter button
            assert host.radio.mode == mode_before, "Radio popup changed mode during active TX!"
            assert host.radio.filter_hz == filt_before, "Radio popup changed IF filter during active TX!"
            app.press_key(FT8_KEY_BACK)  # close Radio popup

            # Advance up to 36s (full 30s even/odd FT8 cycle) until TX keys
            for _ in range(1800):
                app.step(20)
                if host.tx_state == FSX_V3_TX_KEYED:
                    break
            assert host.tx_state == FSX_V3_TX_KEYED
            assert host.last_tx_target_utc_us > 0, "TX did not pass scheduled target_utc_us!"

            host.inject_tx_fault(FSX_V3_TX_FAULT_HIGH_SWR)
            app.step(20)
            assert app.dll.ft8_sim_tx_phase() == 0, "TX phase did not return to IDLE after fault!"
            assert host.tx_state == FSX_V3_TX_IDLE, "tx.clear_fault() was not called!"
            assert len(app.dll.ft8_sim_toast_msg()) > 0, "Fault toast not displayed!"

            # Also verify external radio TX (is_tx == 1) blocks Radio popup mode/BW changes
            host.radio.is_tx = 1
            app.step(20)
            app.tap(140, 20)
            assert app.dll.ft8_sim_popup_id() == 1
            app.tap(76 + 20 + 3 * 102 + 20, 64 + 64 + 20)   # LSB mode button
            app.tap(76 + 20 + 20, 64 + 214 + 20)            # 500Hz filter button
            assert host.radio.mode == mode_before, "Radio popup changed mode while radio.is_tx == 1!"
            assert host.radio.filter_hz == filt_before, "Radio popup changed IF filter while radio.is_tx == 1!"
            app.press_key(FT8_KEY_BACK)
            host.radio.is_tx = 0
            app.step(20)

            # BACK hierarchical exit from OPERATE
            app.press_key(FT8_KEY_BACK)
            assert app.dll.ft8_sim_running() == 0, "BACK on OPERATE idle should exit cleanly"
        finally:
            app.close()

    # Part B: RX-only graceful degradation (MAIN link offline -> TX_GROUP=0)
    with tempfile.TemporaryDirectory(prefix="ft8_v3_t6b_") as td:
        sd = Path(td) / "sd"
        host = MockFsxV3Host(sd, lang=FSX_V3_LANG_EN, rx_only=True, render_fb=True)
        app = SimApp(sim_dir / "ft8_v3_sim.dll", host)
        try:
            assert app.dll.ft8_sim_running() == 1
            app.dll.ft8_sim_arm_tx(5)
            assert app.dll.ft8_sim_tx_phase() == 0, "RX-only mode must refuse TX arm!"
            toast = app.dll.ft8_sim_toast_msg()
            assert b"TX UNAVAILABLE" in toast or b"MAIN LINK OFFLINE" in toast, f"Unexpected RX-only toast: {toast!r}"
            app.render_shot(shot_dir / "ft8_rx_only_en.png", FSX_V3_LANG_EN)
        finally:
            app.close()

    print("[6/7] UI popups, encoders, SWR fault recovery, BACK unwind & RX-only degradation PASSED")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out-dir", type=Path, default=DEFAULT_OUT_DIR)
    parser.add_argument("--sim-dir", type=Path, default=DEFAULT_SIM_DIR)
    parser.add_argument("--shot-dir", type=Path, default=DEFAULT_SHOT_DIR)
    args = parser.parse_args()

    test_1_containers(args.out_dir)
    test_2_ft8_real_wav(args.sim_dir, args.shot_dir)
    test_3_ft8_loopback_auto_adif(args.sim_dir, args.shot_dir)
    test_4_ft4_deep_multisignal(args.sim_dir, args.shot_dir)
    test_5_js8_deep_and_continuation(args.sim_dir, args.shot_dir)
    test_6_ui_popups_fault_degradation(args.sim_dir, args.shot_dir)
    shots = sorted(p.name for p in args.shot_dir.glob("*.png"))
    print(f"[7/7] Bilingual V3 screenshots & zero-0x0000 audit PASSED ({len(shots)} PNGs: {', '.join(shots)})")
    print("\nALL 7 VERIFICATION SUITES PASSED!")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
