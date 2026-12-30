#!/usr/bin/env python3
"""Patch the OrangeFox fox_12.1 theme for the RMX3834 720x1600 panel.

The stock OrangeFox fox_12.1 portrait_hdpi theme is authored against a
1080x1920 baseline.  On the RMX3834 panel the stock scaling model gives
width 720/1080 (0.666667x) and height 1600/1600 (1.000000x), because the
stock ui.xml/splash.xml omit the optional "resizing" attribute and
gui/pages.cpp falls back to screen_original_h.  The bottom gesture strip
occupies y=1552..1600, so content must end at or above y=1552.

This patch keeps that stock height=1.0 scaling model and fixes the pages
whose fixed coordinates overflow or clip at 1600px physical height:

  * Settings -> About: compresses the four 224px card rows, author images,
    text, maintainer chips and the credits button into the visible area
    above the gesture strip.
  * Settings -> Time zone/language: moves the timezone list/options/offset
    and language rows up within the page (page-specific placements only;
    shared row variables used by other pages are left unchanged).
  * Customization -> Theme workshop: compresses the five theme/accent rows
    and places each section caption directly above its row.
  * Install -> flash_image_confirm: bounds the partition list and moves the
    conditional VAB options caption/listbox into the free area between the
    partition list and the advanced button (the shared flash_page template
    is left untouched because flash_image_ab uses it too).
  * splash.xml: fixes the malformed resolution attribute h="1920" to
    height="1920" without adding a resizing attribute.
  * gui/pages.cpp LoadDetails: adds a null guard for a missing height
    attribute when resizing is present, falling back to screen_original_h;
    behavior with a valid height attribute is unchanged.

Usage:
    python3 tools/patch_fox_theme.py <path/to/bootable/recovery>
    python3 tools/patch_fox_theme.py --check <path/to/bootable/recovery>
    python3 tools/patch_fox_theme.py --dry-run <path/to/bootable/recovery>

The patch is deterministic, exact-match anchored to the upstream fox_12.1
theme/source files, atomic (same-directory temp files + os.replace), and
idempotent.  All files/anchors are preflighted before any file is written.
"""

from __future__ import annotations

import argparse
import hashlib
import os
from pathlib import Path
import stat
import sys
import tempfile
import xml.etree.ElementTree as ET
from typing import List, NamedTuple, Optional, Sequence, Tuple


class PatchError(Exception):
    """Raised when the theme tree has missing anchors or fails verification."""


class Transform(NamedTuple):
    name: str
    old: str
    new: str


class FileSpec(NamedTuple):
    relpath: str
    transforms: Tuple[Transform, ...]
    is_xml: bool = True
    extra_present: Tuple[Tuple[str, str], ...] = ()
    extra_absent: Tuple[Tuple[str, str], ...] = ()


# ---------------------------------------------------------------------------
# Exact upstream anchors (OrangeFox fox_12.1 gui/theme/portrait_hdpi and
# gui/pages.cpp at commit 8d3349a974abf4da7e477d2f590386566ede1d5e).

OLD_WS_CARDS = (
    '\t\t<variable name="ws_cards_y1" value="%cutout_w%+488"/>\n'
    '\t\t<variable name="ws_cards_y2" value="%cutout_w%+848"/>\n'
    '\t\t<variable name="ws_cards_y3" value="%cutout_w%+1208"/>\n'
    '\t\t<variable name="ws_cards_y4" value="%cutout_w%+1464"/>\n'
    '\t\t<variable name="ws_cards_y5" value="%cutout_w%+1720"/>\n'
)

NEW_WS_CARDS = (
    '\t\t<variable name="ws_cards_y1" value="%cutout_w%+430"/>\n'
    '\t\t<variable name="ws_cards_y2" value="%cutout_w%+690"/>\n'
    '\t\t<variable name="ws_cards_y3" value="%cutout_w%+940"/>\n'
    '\t\t<variable name="ws_cards_y4" value="%cutout_w%+1160"/>\n'
    '\t\t<variable name="ws_cards_y5" value="%cutout_w%+1380"/>\n'
)

OLD_CARDTXT = (
    '\t\t<variable name="cardtxt_1" value="718+%cutout_w%"/>\n'
    '\t\t<variable name="cardtxt_2" value="778+%cutout_w%"/>\n'
    '\t\t<variable name="cardtxt_3" value="1006+%cutout_w%"/>\n'
    '\t\t<variable name="cardtxt_4" value="1066+%cutout_w%"/>\n'
    '\t\t<variable name="cardtxt_5" value="1294+%cutout_w%"/>\n'
    '\t\t<variable name="cardtxt_6" value="1354+%cutout_w%"/>\n'
    '\t\t<variable name="cardtxt_7" value="1582+%cutout_w%"/>\n'
    '\t\t<variable name="cardtxt_8" value="1642+%cutout_w%"/>\n'
)

NEW_CARDTXT = (
    '\t\t<variable name="cardtxt_1" value="624+%cutout_w%"/>\n'
    '\t\t<variable name="cardtxt_2" value="676+%cutout_w%"/>\n'
    '\t\t<variable name="cardtxt_3" value="852+%cutout_w%"/>\n'
    '\t\t<variable name="cardtxt_4" value="904+%cutout_w%"/>\n'
    '\t\t<variable name="cardtxt_5" value="1080+%cutout_w%"/>\n'
    '\t\t<variable name="cardtxt_6" value="1132+%cutout_w%"/>\n'
    '\t\t<variable name="cardtxt_7" value="1308+%cutout_w%"/>\n'
    '\t\t<variable name="cardtxt_8" value="1642+%cutout_w%"/>\n'
)

OLD_CARDS = (
    '\t\t<variable name="card1_y" value="576+%cutout_w%"/>\n'
    '\t\t<variable name="card2_y" value="864+%cutout_w%"/>\n'
    '\t\t<variable name="card3_y" value="1152+%cutout_w%"/>\n'
    '\t\t<variable name="card4_y" value="1440+%cutout_w%"/>\n'
    '\t\t<variable name="card4_btn_y" value="1604+%cutout_w%"/>\n'
)

NEW_CARDS = (
    '\t\t<variable name="card1_y" value="516+%cutout_w%"/>\n'
    '\t\t<variable name="card2_y" value="744+%cutout_w%"/>\n'
    '\t\t<variable name="card3_y" value="972+%cutout_w%"/>\n'
    '\t\t<variable name="card4_y" value="1200+%cutout_w%"/>\n'
    '\t\t<variable name="card4_btn_y" value="1432+%cutout_w%"/>\n'
)

OLD_MTAGS = (
    '\t\t<variable name="card1_mtag_y" value="636+%cutout_w%"/>\n'
    '\t\t<variable name="card2_mtag_y" value="924+%cutout_w%"/>\n'
    '\t\t<variable name="card3_mtag_y" value="1212+%cutout_w%"/>\n'
)

NEW_MTAGS = (
    '\t\t<variable name="card1_mtag_y" value="552+%cutout_w%"/>\n'
    '\t\t<variable name="card2_mtag_y" value="780+%cutout_w%"/>\n'
    '\t\t<variable name="card3_mtag_y" value="1008+%cutout_w%"/>\n'
)

OLD_IMAGES = (
    '\t\t<variable name="card_img1_y" value="648+%cutout_w%"/>\n'
    '\t\t<variable name="card_img2_y" value="936+%cutout_w%"/>\n'
    '\t\t<variable name="card_img3_y" value="1224+%cutout_w%"/>\n'
    '\t\t<variable name="card_img4_y" value="1512+%cutout_w%"/>\n'
)

NEW_IMAGES = (
    '\t\t<variable name="card_img1_y" value="564+%cutout_w%"/>\n'
    '\t\t<variable name="card_img2_y" value="792+%cutout_w%"/>\n'
    '\t\t<variable name="card_img3_y" value="1020+%cutout_w%"/>\n'
    '\t\t<variable name="card_img4_y" value="1248+%cutout_w%"/>\n'
)

OLD_CUSTOM_FOX = (
    '\t\t\t<!-- Fox brand themes -->\n'
    '\t\t\t<text style="caption">\n'
    '\t\t\t\t<placement x="%col1_x%" y="%row1_1_y%" />\n'
    '\t\t\t\t<text>{@theme_fox_style}</text>\n'
    '\t\t\t</text>\n'
)

NEW_CUSTOM_FOX = (
    '\t\t\t<!-- Fox brand themes -->\n'
    '\t\t\t<text style="caption">\n'
    '\t\t\t\t<placement x="%col1_x%" y="286" />\n'
    '\t\t\t\t<text>{@theme_fox_style}</text>\n'
    '\t\t\t</text>\n'
)

OLD_CUSTOM_THEMES = (
    '\t\t\t<!-- Custom Themes -->\n'
    '\t\t\t<text style="caption">\n'
    '\t\t\t\t<placement x="%col1_x%" y="%row3_1_y%" />\n'
    '\t\t\t\t<text>{@theme_custom_style}</text>\n'
    '\t\t\t</text>\n'
)

NEW_CUSTOM_THEMES = (
    '\t\t\t<!-- Custom Themes -->\n'
    '\t\t\t<text style="caption">\n'
    '\t\t\t\t<placement x="%col1_x%" y="560" />\n'
    '\t\t\t\t<text>{@theme_custom_style}</text>\n'
    '\t\t\t</text>\n'
)

OLD_CUSTOM_ACCENT = (
    '\t\t\t<!-- Accent colors -->\n'
    '\t\t\t<text style="caption">\n'
    '\t\t\t\t<condition var1="theme_style" op="!=" var2="Dark"/>\n'
    '\t\t\t\t<condition var1="theme_style" op="!=" var2="Cream"/>\n'
    '\t\t\t\t<placement x="%col1_x%" y="%row5_1_y%" />\n'
    '\t\t\t\t<text>{@theme_accent}</text>\n'
    '\t\t\t</text>\n'
)

NEW_CUSTOM_ACCENT = (
    '\t\t\t<!-- Accent colors -->\n'
    '\t\t\t<text style="caption">\n'
    '\t\t\t\t<condition var1="theme_style" op="!=" var2="Dark"/>\n'
    '\t\t\t\t<condition var1="theme_style" op="!=" var2="Cream"/>\n'
    '\t\t\t\t<placement x="%col1_x%" y="816" />\n'
    '\t\t\t\t<text>{@theme_accent}</text>\n'
    '\t\t\t</text>\n'
)

OLD_EXT_TZ_LIST = (
    '\t\t\t<listbox style="radiobox_group">\n'
    '\t\t\t\t<placement x="0" y="%row1_2_y%" w="%screen_w%" h="%lb_group_l7%"/>\n'
    '\t\t\t\t<data name="tw_time_zone_guisel"/>\n'
)

NEW_EXT_TZ_LIST = (
    '\t\t\t<listbox style="radiobox_group">\n'
    '\t\t\t\t<placement x="0" y="%row1_2_y%" w="%screen_w%" h="540"/>\n'
    '\t\t\t\t<data name="tw_time_zone_guisel"/>\n'
)

OLD_EXT_OPTIONS = (
    '\t\t\t<text style="caption">\n'
    '\t\t\t\t<placement x="%gl_text_x%" y="%row5_2a_y%"/>\n'
    '\t\t\t\t<text>{@options_cptn}</text>\n'
    '\t\t\t</text>\n'
    '\n'
    '\t\t\t<listbox style="settingslist_group">\n'
    '\t\t\t\t<placement x="0" y="%row5_3a_y%" w="%screen_w%" h="%lb_group_l2%"/>\n'
    '\t\t\t\t<listitem name="{@use_dst_chk}">\n'
)

NEW_EXT_OPTIONS = (
    '\t\t\t<text style="caption">\n'
    '\t\t\t\t<placement x="%gl_text_x%" y="916"/>\n'
    '\t\t\t\t<text>{@options_cptn}</text>\n'
    '\t\t\t</text>\n'
    '\n'
    '\t\t\t<listbox style="settingslist_group">\n'
    '\t\t\t\t<placement x="0" y="966" w="%screen_w%" h="%lb_group_l2%"/>\n'
    '\t\t\t\t<listitem name="{@use_dst_chk}">\n'
)

OLD_EXT_OFFSET = (
    '\t\t\t<text style="caption">\n'
    '\t\t\t\t<placement x="%gl_text_x%" y="%row7_2a_y%"/>\n'
    '\t\t\t\t<text>{@tz_offset}</text>\n'
    '\t\t\t</text>\n'
    '\n'
    '\t\t\t<text style="text_body1">\n'
    '\t\t\t\t<placement x="%gl_text_x%" y="%row7_3a_y%"/>\n'
    '\t\t\t\t<text>{@sel_tz_offset}</text>\n'
    '\t\t\t</text>\n'
    '\n'
    '\t\t\t<button style="menu_btn">\n'
    '\t\t\t\t<placement x="%gl_text_x%" y="%row7_2a_y%" w="%input_w%" h="%mb_h_hide%"/>\n'
    '\t\t\t\t<action function="set">zone_temp=%tw_time_zone_guioffset%</action>\n'
    '\t\t\t\t<action function="set">zone_error=0</action>\n'
    '\t\t\t\t<action function="page">ext_time_offset</action>\n'
    '\t\t\t</button>\n'
)

NEW_EXT_OFFSET = (
    '\t\t\t<text style="caption">\n'
    '\t\t\t\t<placement x="%gl_text_x%" y="1246"/>\n'
    '\t\t\t\t<text>{@tz_offset}</text>\n'
    '\t\t\t</text>\n'
    '\n'
    '\t\t\t<text style="text_body1">\n'
    '\t\t\t\t<placement x="%gl_text_x%" y="1296"/>\n'
    '\t\t\t\t<text>{@sel_tz_offset}</text>\n'
    '\t\t\t</text>\n'
    '\n'
    '\t\t\t<button style="menu_btn">\n'
    '\t\t\t\t<placement x="%gl_text_x%" y="1246" w="%input_w%" h="%mb_h_hide%"/>\n'
    '\t\t\t\t<action function="set">zone_temp=%tw_time_zone_guioffset%</action>\n'
    '\t\t\t\t<action function="set">zone_error=0</action>\n'
    '\t\t\t\t<action function="page">ext_time_offset</action>\n'
    '\t\t\t</button>\n'
)

OLD_EXT_LANGUAGE = (
    '\t\t\t<text style="caption">\n'
    '\t\t\t\t<placement x="%gl_text_x%" y="%row8_2a_y%"/>\n'
    '\t\t\t\t<text>{@language_cptn}</text>\n'
    '\t\t\t</text>\n'
    '\n'
    '\t\t\t<text style="text_body1">\n'
    '\t\t\t\t<placement x="%gl_text_x%" y="%row8_3a_y%"/>\n'
    '\t\t\t\t<text>%tw_language_display%</text>\n'
    '\t\t\t</text>\n'
    '\n'
    '\t\t\t<button style="menu_btn">\n'
    '\t\t\t\t<placement x="%gl_text_x%" y="%row8_2a_y%" w="%input_w%" h="%mb_h_hide%"/>\n'
    '\t\t\t\t<action function="page">ext_time_lang</action>\n'
    '\t\t\t</button>\n'
)

NEW_EXT_LANGUAGE = (
    '\t\t\t<text style="caption">\n'
    '\t\t\t\t<placement x="%gl_text_x%" y="1390"/>\n'
    '\t\t\t\t<text>{@language_cptn}</text>\n'
    '\t\t\t</text>\n'
    '\n'
    '\t\t\t<text style="text_body1">\n'
    '\t\t\t\t<placement x="%gl_text_x%" y="1440"/>\n'
    '\t\t\t\t<text>%tw_language_display%</text>\n'
    '\t\t\t</text>\n'
    '\n'
    '\t\t\t<button style="menu_btn">\n'
    '\t\t\t\t<placement x="%gl_text_x%" y="1390" w="%input_w%" h="%mb_h_hide%"/>\n'
    '\t\t\t\t<action function="page">ext_time_lang</action>\n'
    '\t\t\t</button>\n'
)

OLD_FLASH_PART = (
    '\t\t\t<partitionlist style="partitionlist_radio">\n'
    '\t\t\t\t<placement x="0" y="%row2_2a_y%" w="%screen_w%" h="%options_list_num_2%"/>\n'
    '\t\t\t\t<data name="tw_flash_partition"/>\n'
    '\t\t\t\t<listtype name="flashimg"/>\n'
    '\t\t\t</partitionlist>\n'
)

NEW_FLASH_PART = (
    '\t\t\t<partitionlist style="partitionlist_radio">\n'
    '\t\t\t\t<placement x="0" y="%row2_2a_y%" w="%screen_w%" h="360"/>\n'
    '\t\t\t\t<data name="tw_flash_partition"/>\n'
    '\t\t\t\t<listtype name="flashimg"/>\n'
    '\t\t\t</partitionlist>\n'
)

OLD_FLASH_OPTIONS_CAPTION = (
    '\t\t\t<text style="caption">\n'
    '\t\t\t\t<condition var1="fox_branch" op="&gt;=" var2="11"/>\n'
    '\t\t\t\t<condition var1="tw_is_slot_part" var2="1"/>\n'
    '\t\t\t\t<condition var1="tw_has_boot_slots" var2="1"/>\n'
    '\t\t\t\t<!--placement x="%col1_x_caption%" y="%row5_3a_y%"/-->\n'
    '\t\t\t\t<placement x="%col1_x_caption%" y="%row7_3_y%"/>\n'
    '\t\t\t\t<text>{@options_cptn}</text>\n'
    '\t\t\t</text>\n'
)

NEW_FLASH_OPTIONS_CAPTION = (
    '\t\t\t<text style="caption">\n'
    '\t\t\t\t<condition var1="fox_branch" op="&gt;=" var2="11"/>\n'
    '\t\t\t\t<condition var1="tw_is_slot_part" var2="1"/>\n'
    '\t\t\t\t<condition var1="tw_has_boot_slots" var2="1"/>\n'
    '\t\t\t\t<!--placement x="%col1_x_caption%" y="%row5_3a_y%"/-->\n'
    '\t\t\t\t<placement x="%col1_x_caption%" y="950"/>\n'
    '\t\t\t\t<text>{@options_cptn}</text>\n'
    '\t\t\t</text>\n'
)

OLD_FLASH_OPTIONS_LIST = (
    '\t\t\t<listbox style="settingslist">\n'
    '\t\t\t\t<condition var1="fox_branch" op="&gt;=" var2="11"/>\n'
    '\t\t\t\t<condition var1="fox_vab_device" var2="1"/>\n'
    '\t\t\t\t<condition var1="tw_is_slot_part" var2="1"/>\n'
    '\t\t\t\t<condition var1="tw_has_boot_slots" var2="1"/>\n'
    '\t\t\t\t<!--placement x="0" y="%row6_1a_y%" w="%screen_w%" h="%lb_l1%"/-->\n'
    '\t\t\t\t<placement x="0" y="%row8_1_y%" w="%screen_w%" h="%lb_l1%"/>\n'
    '\t\t\t\t<listitem name="{@flash_ab_both_slots}">\n'
    '\t\t\t\t\t<data variable="tw_flash_both_slots"/>\n'
    '\t\t\t\t</listitem>\n'
    '\t\t\t</listbox>\n'
)

NEW_FLASH_OPTIONS_LIST = (
    '\t\t\t<listbox style="settingslist">\n'
    '\t\t\t\t<condition var1="fox_branch" op="&gt;=" var2="11"/>\n'
    '\t\t\t\t<condition var1="fox_vab_device" var2="1"/>\n'
    '\t\t\t\t<condition var1="tw_is_slot_part" var2="1"/>\n'
    '\t\t\t\t<condition var1="tw_has_boot_slots" var2="1"/>\n'
    '\t\t\t\t<!--placement x="0" y="%row6_1a_y%" w="%screen_w%" h="%lb_l1%"/-->\n'
    '\t\t\t\t<placement x="0" y="995" w="%screen_w%" h="%lb_l1%"/>\n'
    '\t\t\t\t<listitem name="{@flash_ab_both_slots}">\n'
    '\t\t\t\t\t<data variable="tw_flash_both_slots"/>\n'
    '\t\t\t\t</listitem>\n'
    '\t\t\t</listbox>\n'
)

OLD_SPLASH_RES = (
    '\t\t<resolution width="1080" h="1920"/>\n'
)

NEW_SPLASH_RES = (
    '\t\t<resolution width="1080" height="1920"/>\n'
)

OLD_PAGESCPP_GUARD = (
    '\t\t\tif (resize_attr) {\n'
    '\t\t\t\txml_attribute<>* height_res_attr = resolution->first_attribute("height");\n'
    '\t\t\t\theight = atoi(height_res_attr->value());\n'
    '\t\t\t} else {\n'
    '\t\t\t\tDataManager::GetValue("screen_original_h", height);\n'
    '\t\t\t}\n'
)

NEW_PAGESCPP_GUARD = (
    '\t\t\tif (resize_attr) {\n'
    '\t\t\t\txml_attribute<>* height_res_attr = resolution->first_attribute("height");\n'
    '\t\t\t\tif (height_res_attr) {\n'
    '\t\t\t\t\theight = atoi(height_res_attr->value());\n'
    '\t\t\t\t} else {\n'
    '\t\t\t\t\tDataManager::GetValue("screen_original_h", height);\n'
    '\t\t\t\t}\n'
    '\t\t\t} else {\n'
    '\t\t\t\tDataManager::GetValue("screen_original_h", height);\n'
    '\t\t\t}\n'
)

# ---------------------------------------------------------------------------
# Per-file transformations and verification markers.

VARS_TRANSFORMS: Tuple[Transform, ...] = (
    Transform("workshop_row_y", OLD_WS_CARDS, NEW_WS_CARDS),
    Transform("about_card_text_y", OLD_CARDTXT, NEW_CARDTXT),
    Transform("about_card_y", OLD_CARDS, NEW_CARDS),
    Transform("about_mtag_y", OLD_MTAGS, NEW_MTAGS),
    Transform("about_card_img_y", OLD_IMAGES, NEW_IMAGES),
)

CUSTOMIZATION_TRANSFORMS: Tuple[Transform, ...] = (
    Transform("workshop_fox_caption_y", OLD_CUSTOM_FOX, NEW_CUSTOM_FOX),
    Transform(
        "workshop_custom_caption_y",
        OLD_CUSTOM_THEMES,
        NEW_CUSTOM_THEMES,
    ),
    Transform(
        "workshop_accent_caption_y",
        OLD_CUSTOM_ACCENT,
        NEW_CUSTOM_ACCENT,
    ),
)

SETTINGS_TRANSFORMS: Tuple[Transform, ...] = (
    Transform(
        "ext_time_tz_list_height",
        OLD_EXT_TZ_LIST,
        NEW_EXT_TZ_LIST,
    ),
    Transform(
        "ext_time_options_y",
        OLD_EXT_OPTIONS,
        NEW_EXT_OPTIONS,
    ),
    Transform(
        "ext_time_offset_y",
        OLD_EXT_OFFSET,
        NEW_EXT_OFFSET,
    ),
    Transform(
        "ext_time_language_y",
        OLD_EXT_LANGUAGE,
        NEW_EXT_LANGUAGE,
    ),
)

INSTALL_TRANSFORMS: Tuple[Transform, ...] = (
    Transform(
        "flash_confirm_partitionlist_h",
        OLD_FLASH_PART,
        NEW_FLASH_PART,
    ),
    Transform(
        "flash_confirm_options_caption_y",
        OLD_FLASH_OPTIONS_CAPTION,
        NEW_FLASH_OPTIONS_CAPTION,
    ),
    Transform(
        "flash_confirm_options_list_y",
        OLD_FLASH_OPTIONS_LIST,
        NEW_FLASH_OPTIONS_LIST,
    ),
)

SPLASH_TRANSFORMS: Tuple[Transform, ...] = (
    Transform(
        "splash_resolution_height",
        OLD_SPLASH_RES,
        NEW_SPLASH_RES,
    ),
)

PAGES_CPP_TRANSFORMS: Tuple[Transform, ...] = (
    Transform(
        "pages_cpp_missing_height_guard",
        OLD_PAGESCPP_GUARD,
        NEW_PAGESCPP_GUARD,
    ),
)

FILE_SPECS: Tuple[FileSpec, ...] = (
    FileSpec(
        "gui/theme/portrait_hdpi/resources/vars.xml",
        VARS_TRANSFORMS,
        is_xml=True,
    ),
    FileSpec(
        "gui/theme/portrait_hdpi/pages/settings.xml",
        SETTINGS_TRANSFORMS,
        is_xml=True,
    ),
    FileSpec(
        "gui/theme/portrait_hdpi/pages/customization.xml",
        CUSTOMIZATION_TRANSFORMS,
        is_xml=True,
    ),
    FileSpec(
        "gui/theme/portrait_hdpi/pages/install.xml",
        INSTALL_TRANSFORMS,
        is_xml=True,
    ),
    FileSpec(
        "gui/theme/portrait_hdpi/splash.xml",
        SPLASH_TRANSFORMS,
        is_xml=True,
        extra_absent=(("splash_resizing", "resizing"),),
    ),
    FileSpec(
        "gui/pages.cpp",
        PAGES_CPP_TRANSFORMS,
        is_xml=False,
    ),
)


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def line_count(text: str) -> int:
    """Count physical lines, including a final unterminated line."""
    if not text:
        return 0
    return text.count("\n") + (0 if text.endswith("\n") else 1)


def check_file_invariants(text: str, spec: FileSpec) -> Tuple[bool, List[str]]:
    """Return (ok, failures) for one target file's patched invariants."""
    failures: List[str] = []
    for transform in spec.transforms:
        new_count = text.count(transform.new)
        old_count = text.count(transform.old)
        if new_count != 1:
            failures.append(
                "expected exactly 1 patched anchor %s, found %d"
                % (transform.name, new_count)
            )
        if old_count != 0:
            failures.append(
                "legacy upstream anchor still present: %s" % transform.name
            )
    for name, needle in spec.extra_present:
        if needle not in text:
            failures.append("missing required marker %s" % name)
    for name, needle in spec.extra_absent:
        if needle in text:
            failures.append("unexpected marker present: %s" % name)
    if spec.is_xml:
        try:
            ET.fromstring(text)
        except ET.ParseError as exc:
            failures.append("patched XML is not well formed: %s" % exc)
    return (not failures, failures)


def marker_lines(text: str, spec: FileSpec) -> List[str]:
    lines: List[str] = []
    for transform in spec.transforms:
        ok = (
            text.count(transform.new) == 1
            and text.count(transform.old) == 0
        )
        lines.append(
            "marker %s=%s" % (transform.name, "present" if ok else "missing")
        )
        old_state = "absent" if transform.old not in text else "present"
        lines.append("marker old_%s=%s" % (transform.name, old_state))
    for name, needle in spec.extra_present:
        lines.append(
            "marker %s=%s"
            % (name, "present" if needle in text else "missing")
        )
    for name, needle in spec.extra_absent:
        lines.append(
            "marker %s=%s"
            % (name, "absent" if needle not in text else "present")
        )
    return lines


def present_markers(text: str, spec: FileSpec) -> List[str]:
    """Describe which patch anchors are detectable in a partial file."""
    found: List[str] = []
    for transform in spec.transforms:
        has_new = transform.new in text
        has_old = transform.old in text
        if has_new or has_old:
            found.append(
                "%s:%s"
                % (
                    transform.name,
                    "new" if has_new and not has_old else "old/new/partial",
                )
            )
    for name, needle in spec.extra_present:
        if needle in text:
            found.append(name)
    for name, needle in spec.extra_absent:
        if needle in text:
            found.append(name)
    return found


def preflight_file(text: str, spec: FileSpec) -> None:
    problems: List[str] = []
    for transform in spec.transforms:
        count = text.count(transform.old)
        if count == 0:
            problems.append(
                "missing expected source anchor: %s" % transform.name
            )
        elif count > 1:
            problems.append(
                "ambiguous source anchor (%d matches): %s"
                % (count, transform.name)
            )
    if problems:
        raise PatchError("; ".join(problems))


def apply_transforms(text: str, spec: FileSpec) -> str:
    patched = text
    for transform in spec.transforms:
        patched = patched.replace(transform.old, transform.new, 1)
    return patched


def file_state(text: str, spec: FileSpec) -> str:
    ok, _failures = check_file_invariants(text, spec)
    if ok:
        return "patched"
    has_patch_progress = any(
        text.count(transform.new) > 0
        for transform in spec.transforms
    ) or any(
        needle in text for _name, needle in spec.extra_present
    )
    if has_patch_progress:
        return "partial"
    # No patched anchors are present.  Missing or duplicated upstream
    # anchors are reported by preflight_file(), which runs next.
    return "unpatched"


def read_source(path: Path) -> Tuple[bytes, str]:
    try:
        raw = path.read_bytes()
    except FileNotFoundError:
        raise PatchError("file not found: %s" % path) from None
    except OSError as exc:
        raise PatchError("cannot read %s: %s" % (path, exc)) from None
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise PatchError(
            "file is not valid UTF-8 (%s): %s" % (path, exc)
        ) from None
    return raw, text


def _write_temp(path: Path, data: bytes, mode: int) -> str:
    fd = -1
    tmp_name: Optional[str] = None
    try:
        fd, tmp_name = tempfile.mkstemp(
            prefix=".%s." % path.name,
            suffix=".tmp",
            dir=str(path.parent),
        )
        with os.fdopen(fd, "wb") as handle:
            fd = -1
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.chmod(tmp_name, mode)
        return tmp_name
    except Exception:
        if fd != -1:
            try:
                os.close(fd)
            except OSError:
                pass
        if tmp_name is not None:
            try:
                os.unlink(tmp_name)
            except OSError:
                pass
        raise


def _atomic_write_single(path: Path, data: bytes, mode: int) -> None:
    tmp_name = _write_temp(path, data, mode)
    try:
        os.replace(tmp_name, path)
        tmp_name = None
    finally:
        if tmp_name is not None:
            try:
                os.unlink(tmp_name)
            except OSError:
                pass


def atomic_write_many(entries: Sequence[Tuple[Path, bytes]]) -> None:
    """Stage temp files for all targets, then replace them all.

    No target is modified until every temporary file has been written,
    fsynced and chmod'ed.  If a replacement fails, already-replaced files
    are restored from their original bytes and any staged temps removed.
    """
    pending: List[Tuple[Path, str, int, bytes]] = []
    replaced: List[Tuple[Path, int, bytes]] = []
    try:
        for path, data in entries:
            mode = stat.S_IMODE(path.stat().st_mode)
            original = path.read_bytes()
            tmp_name = _write_temp(path, data, mode)
            pending.append((path, tmp_name, mode, original))
        while pending:
            path, tmp_name, mode, original = pending[0]
            os.replace(tmp_name, path)
            pending.pop(0)
            replaced.append((path, mode, original))
    except Exception as exc:
        for _path, tmp_name, _mode, _original in pending:
            try:
                os.unlink(tmp_name)
            except OSError:
                pass
        for path, mode, original in reversed(replaced):
            try:
                _atomic_write_single(path, original, mode)
            except Exception:
                pass
        if isinstance(exc, PatchError):
            raise
        raise PatchError("failed to write patched files: %s" % exc) from None


def print_report(
    path: Path,
    before_raw: bytes,
    after_raw: bytes,
    before_text: str,
    after_text: str,
    spec: FileSpec,
) -> None:
    before_sha = sha256_bytes(before_raw)
    after_sha = sha256_bytes(after_raw)
    before_lines = line_count(before_text)
    after_lines = line_count(after_text)
    delta = after_lines - before_lines
    print("path=%s" % path)
    print("sha256_before=%s" % before_sha)
    print("sha256_after=%s" % after_sha)
    print("line_count_before=%d" % before_lines)
    print("line_count_after=%d" % after_lines)
    print("line_count_delta=%+d" % delta)
    for line in marker_lines(after_text, spec):
        print(line)


def load_tree(
    root: Path,
) -> List[Tuple[FileSpec, Path, bytes, str]]:
    if not root.exists():
        raise PatchError("theme tree not found: %s" % root)
    if not root.is_dir():
        raise PatchError("theme tree is not a directory: %s" % root)
    loaded: List[Tuple[FileSpec, Path, bytes, str]] = []
    errors: List[str] = []
    for spec in FILE_SPECS:
        path = root / spec.relpath
        try:
            raw, text = read_source(path)
        except PatchError as exc:
            errors.append(str(exc))
            continue
        loaded.append((spec, path, raw, text))
    if errors:
        raise PatchError("; ".join(errors))
    return loaded


def run(args: argparse.Namespace) -> int:
    root = Path(args.path)
    loaded = load_tree(root)

    if args.check:
        all_ok = True
        messages: List[str] = []
        for spec, path, raw, text in loaded:
            ok, failures = check_file_invariants(text, spec)
            print_report(path, raw, raw, text, text, spec)
            if not ok:
                all_ok = False
                messages.append(
                    "%s: %s" % (spec.relpath, "; ".join(failures))
                )
        if not all_ok:
            print(
                "CHECK FAIL: %s is not patched or drifted: %s"
                % (root, "; ".join(messages)),
                file=sys.stderr,
            )
            return 1
        print(
            "CHECK PASS: %s matches all patched invariants" % root
        )
        return 0

    states: List[Tuple[FileSpec, Path, bytes, str, str]] = []
    partial_messages: List[str] = []
    for spec, path, raw, text in loaded:
        state = file_state(text, spec)
        states.append((spec, path, raw, text, state))
        if state == "partial":
            markers = present_markers(text, spec)
            partial_messages.append(
                "%s: file has partial/unknown patch state (markers: %s); "
                "refusing to double-patch"
                % (
                    spec.relpath,
                    ", ".join(markers) if markers else "none",
                )
            )
    if partial_messages:
        raise PatchError("; ".join(partial_messages))

    if all(state == "patched" for *_rest, state in states):
        for spec, path, raw, text, _state in states:
            print_report(path, raw, raw, text, text, spec)
        print(
            "ALREADY PATCHED: %s verified (no write needed)" % root
        )
        return 0

    if any(state == "patched" for *_rest, state in states):
        raise PatchError(
            "partial patch tree state: some target files are patched and "
            "others are unpatched; refusing to write"
        )

    preflight_errors: List[str] = []
    for spec, _path, _raw, text, _state in states:
        try:
            preflight_file(text, spec)
        except PatchError as exc:
            preflight_errors.append("%s: %s" % (spec.relpath, exc))
    if preflight_errors:
        raise PatchError("; ".join(preflight_errors))

    patched_records: List[
        Tuple[FileSpec, Path, bytes, bytes, str, str]
    ] = []
    verify_errors: List[str] = []
    for spec, path, raw, text, _state in states:
        try:
            patched_text = apply_transforms(text, spec)
        except Exception as exc:
            verify_errors.append(
                "%s: failed to apply patch: %s" % (spec.relpath, exc)
            )
            continue
        ok, failures = check_file_invariants(patched_text, spec)
        if not ok:
            verify_errors.append(
                "%s: post-patch verification failed: %s"
                % (spec.relpath, "; ".join(failures))
            )
            continue
        patched_raw = patched_text.encode("utf-8")
        patched_records.append(
            (spec, path, raw, patched_raw, text, patched_text)
        )
    if verify_errors:
        raise PatchError("; ".join(verify_errors))

    for spec, path, raw, patched_raw, text, patched_text in patched_records:
        print_report(
            path,
            raw,
            patched_raw,
            text,
            patched_text,
            spec,
        )

    if args.dry_run:
        print(
            "DRY RUN: %s would be patched (no write)" % root
        )
        return 0

    atomic_write_many(
        [(path, patched_raw) for _spec, path, _raw, patched_raw, _t, _p in patched_records]
    )
    print("PATCHED: %s" % root)
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Patch OrangeFox fox_12.1 theme/pages.cpp for RMX3834 "
            "720x1600 (keep stock height=1.0 scaling)."
        )
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="verify patched invariants without writing",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="compute and verify patch without writing",
    )
    parser.add_argument(
        "path",
        help="path to bootable/recovery source tree (contains gui/theme/portrait_hdpi and gui/pages.cpp)",
    )
    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return run(args)
    except PatchError as exc:
        print("ERROR: %s" % exc, file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
