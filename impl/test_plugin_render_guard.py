#!/usr/bin/env python3
"""Static policy checks for the R13b cacheable plugin-rendering path."""
from __future__ import annotations

import re
import struct
import unittest
from pathlib import Path

APPS = Path(__file__).resolve().parents[1] / "apps"
OUT = Path(__file__).resolve().parents[1] / "out"
RENDERED = ("audiocap", "cube3d", "dmrdiag", "freqhud", "sysinfo", "touchcal", "vfpbench", "demo")
DYNAMIC = ("vfpbench",)
STATIC = tuple(name for name in RENDERED if name not in DYNAMIC and name != "cube3d")
DRAW_CALL = re.compile(r"api->(?:fill_[a-z0-9_]+|draw_[a-z0-9_]+|frosted_[a-z0-9_]+|blend_[a-z0-9_]+)\s*\(\s*([^,]+)")


class PluginRenderPolicyTests(unittest.TestCase):
    def test_render_buffer_selectors_enforce_renderer_class(self) -> None:
        helper = (APPS / "fxa_render.h").read_text(encoding="utf-8")
        self.assertIn("api->get_offscreen_fb()", helper)
        self.assertIn("FSX_MEM_WRITE | FSX_MEM_CACHEABLE | FSX_MEM_FRAMEBUFFER", helper)
        self.assertIn("regions[i].size >= FXA_RENDER_BYTES", helper)
        self.assertIn("fxa_get_render_fb_dynamic", helper)
        self.assertIn("fxa_get_render_fb_static", helper)
        self.assertIn("regions[i].base == back", helper)
        self.assertLess(helper.index("has_cacheable_range == 0u"), helper.index("api->pool_alloc(FXA_RENDER_BYTES"))
        self.assertIn("api->pool_alloc(FXA_RENDER_BYTES", helper)
        self.assertIn("candidate >= regions[i].base", helper)
        self.assertIn("candidate - regions[i].base", helper)
        self.assertIn("regions[i].base == back", helper)
        self.assertIn("api->blit_rect(display_fb", helper)

    def test_all_packaged_plugins_select_cacheable_render_target(self) -> None:
        for stem in RENDERED:
            with self.subTest(plugin=stem):
                source = (APPS / f"{stem}_fxa.c").read_text(encoding="utf-8")
                self.assertIn('#include "fxa_render.h"', source)
                if stem == "cube3d":
                    # CUBE3D keeps its small, cacheable B0 canvas to avoid
                    # adding a full-frame copy to its high-rate rasterizer.
                    self.assertIn("FXA_OFFSCREEN_B0_ADDR", source)
                    self.assertIn("fxa_present(api, back, fb)", source)
                    self.assertIn("run_cube3d(api, fb, 0u)", source)
                else:
                    expected = "fxa_get_render_fb_dynamic(api)" if stem in DYNAMIC else "fxa_get_render_fb_static(api)"
                    self.assertIn(expected, source, f"{stem}: wrong renderer class selector")
                self.assertTrue("fxa_present(" in source or "api->blit_rect" in source,
                                f"{stem}: missing framebuffer presentation")
                for target in DRAW_CALL.findall(source):
                    expression = target.strip()
                    self.assertNotIn("get_gr2_framebuffer", expression,
                                     f"{stem}: drawing primitive targets GR2 directly")
                    self.assertNotIn("get_display_fb", expression,
                                     f"{stem}: drawing primitive targets the display buffer")
        # Static fallback may use an inactive framebuffer pool only; dynamic
        # renderers have no path from their selector to that fallback.
        helper = (APPS / "fxa_render.h").read_text(encoding="utf-8")
        dynamic = helper[helper.index("fxa_get_render_fb_dynamic"):helper.index("fxa_get_render_fb_static")]
        static = helper[helper.index("fxa_get_render_fb_static"):]
        self.assertNotIn("FSX_MEM_FRAMEBUFFER", dynamic)
        self.assertIn("FSX_MEM_FRAMEBUFFER", static)
        self.assertIn("fb - regions[i].base", static)

    def test_cube3d_uses_r12_top_bar_and_tap_target(self) -> None:
        source = (APPS / "cube3d_fxa.c").read_text(encoding="utf-8")
        self.assertIn("dst_fb, 10, 6, 780, 42", source)
        self.assertIn("down != 0 && was_down == 0 && ty >= 4 && ty < 52", source)
        self.assertRegex(source, r"run_cube3d\(api,\s*fb,\s*0u\)")
        self.assertNotIn("run_cube3d(api, fxa_get_display_fb", source)
        self.assertNotIn("780, 126", source)
        self.assertNotIn("96, 72", source)

    def test_production_sd_package_contains_only_v3_apps(self) -> None:
        package_dir = OUT / "SD" / "FTX-1" / "APP"
        packages = sorted(package_dir.glob("*.ftx1app"))
        self.assertEqual(len(packages), 10)
        self.assertTrue(all(path.read_bytes()[:4] == b"FXV3" for path in packages))
        self.assertEqual(list(package_dir.glob("*.FXA")), [])
        self.assertEqual(list(package_dir.glob("*.FXS")), [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
