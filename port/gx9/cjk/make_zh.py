#!/usr/bin/env python3
"""Write lang/zh.txt from a curated zh-CN translation table.

Every key is resolved against the *local copy* of the upstream master `lang/en.txt` (copied verbatim from
repo/developer/lang/en.txt): exact match first, else a unique substring match.  That guarantees the English line in
zh.txt is byte-for-byte the source string mklang.py hashes (FNV-1a); a typo cannot silently produce a STALE entry.

usage: python3 make_zh.py [--check]
"""
import os, sys
HERE = os.path.dirname(os.path.abspath(__file__))
EN = os.path.join(HERE, 'lang', 'en.txt')
OUT = os.path.join(HERE, 'lang', 'zh.txt')

def unesc(s): return s.replace('\\n', '\n').replace('\\\\', '\\')

def english_lines():
    lines = []
    for raw in open(EN, encoding='utf-8'):
        line = raw.rstrip('\n')
        if line and not line.startswith('#'):
            lines.append(unesc(line))
    return lines

# (group comment, [(key, Chinese, unsure)])
GROUPS = [
("Interface page: repo/developer/src/pages.c:227-235 (Language / Menu style / S9 menu guide line / Accent colour)", [
    ("Language", "语言", False),
    ("Auto follows the camera's language", "自动跟随相机的语言。译文从存储卡上的 NOVALANG.BIN 读取；没有该文件时 NOVA 保持英文", False),
    ("Menu style", "菜单样式", False),
    ("Lumix S9: a short MENU press", "Lumix S9：短按 MENU 会打开一个 S9 风格菜单，用于相机设置和 NOVA；长按 MENU 仍会打开这个 NOVA 菜单", False),
    ("S9 menu guide line", "S9 菜单辅助线", False),
    ("Soft keys at the bottom of the S9 menu", "S9 菜单底部的软键（关闭 = 采用 S9 的原始行距）", False),
    ("S9 selection colour", "S9 选中颜色", False),
    ("Yellow as in the S9 manual art", "S9 说明书插图里的黄色（默认），或真机 S9 屏幕的琥珀色", False),
    ("Accent colour", "强调色", False),
    ("Open NOVA with", "打开 NOVA 的按键", False),
    ("A short press keeps its normal camera function", "短按保留该按键原本的相机功能", False),
    ("Status chip in live view", "实时取景状态标签", False),
    ("Shows the active look while shooting", "拍摄时显示当前生效的预设", False),
    ("Start-up indicator", "启动指示", False),
    ("Shows that NOVA is starting", "显示 NOVA 正在启动以及何时就绪，随后自动消失：屏幕上的标签和/或相机的指示灯", False),
    ("Touch control", "触摸控制", False),
    ("On by default: tap any row", "默认开启：点击任意一行、拖动滚动、从左侧边缘滑动返回。关闭后：NOVA 菜单忽略触摸（菜单打开时，触摸面板仍不会传给相机）", False),
]),
("Choice values drawn through tr() (pages.c:214-235)", [
    ("OFF", "关", False),
    ("ON", "开", False),
    ("Stock", "原厂", False),
    ("S9 colours", "S9 色彩", False),
    ("Lumix yellow", "Lumix 黄", False),
    ("Yellow (S9)", "黄色（S9）", False),
    ("Amber", "琥珀色", False),
]),
("Page titles and settings page names (pages.c:262-276)", [
    ("Firmware", "固件", False),
    ("Shutter count", "快门次数", False),
    ("Releases counted by the camera", "相机自出厂以来记录的快门释放次数", False),
    ("NOVA settings", "NOVA 设置", False),
    ("Reset NOVA settings", "重置 NOVA 设置", False),
    ("Camera settings", "相机设置", False),
    ("Video", "视频", False),
    ("Exposure", "曝光", False),
    ("Focus", "对焦", False),
    ("Overlays", "叠加显示", False),
    ("Interface", "界面", False),
    ("Tools", "工具", False),
    ("About", "关于", False),
]),
("Common menu words (exact strings that exist in en.txt; words with no source string are not invented)", [
    ("On", "开", False),
    ("Off", "关", False),
    ("Delete", "删除", False),
    ("Cancel", "取消", False),
    ("Back", "返回", False),
    ("Select", "选择", False),
    ("Change", "更改", False),
    ("Load", "读取", False),
    ("Done", "完成", False),
    ("Add", "添加", False),
    ("Sorting", "排序", False),
    ("Reset", "重置", False),
    ("Display", "显示", False),
    ("Playback", "回放", False),
    ("Setup", "设置", False),
    ("Yes, go ahead", "是，继续", False),
    ("This cannot be undone.", "此操作无法撤销。", False),
    ("Auto save + reload", "自动保存并重新加载", False),
]),
("Lumix S9 menu labels (s9menu.c:303-396)", [
    ("Image Quality", "画质", False),
    ("Flash", "闪光灯", False),
    ("Others (Photo)", "其他（照片）", False),
    ("Image Format", "图像格式", False),
    ("Others (Video)", "其他（视频）", False),
    ("Focus/Shutter", "对焦/快门", False),
    ("Operation", "操作", False),
    ("(Photo)", "（照片）", False),
    ("(Video)", "（视频）", False),
    ("Lens", "镜头", False),
    ("Monitor", "监视器", False),
    ("IN/OUT", "输入/输出", False),
    ("Setting", "设定", False),
    ("Playback Mode", "回放模式", False),
    ("Process Image", "图像处理", False),
    ("Delete Info", "删除信息", False),
    ("Edit Image", "图像编辑", False),
    ("Others", "其他", False),
    ("My Menu", "我的菜单", False),
    ("Edit My Menu", "编辑我的菜单", False),
    ("Page 1", "第 1 页", False),
    ("Page 2", "第 2 页", False),
    ("Page 3", "第 3 页", False),
]),
("Camera menu names (s9names.inc)", [
    ("AF Assist Light", "AF 辅助灯", False),
    ("AF/AE Lock Hold", "AF/AE 锁定保持", False),
    ("Add/Delete Info.", "添加/删除信息", False),
    ("Aspect Ratio", "宽高比", False),
    ("Auto ISO", "自动 ISO", False),
    ("Auto Review", "自动回放", False),
    ("Beep", "提示音", False),
    ("Blinking Highlights", "高光闪烁", False),
    ("Burst Shot Setting", "连拍设置", False),
    ("Card Format", "格式化存储卡", False),
    ("Card/File", "存储卡/文件", False),
    ("Clock Set", "时钟设置", False),
    ("Color Space", "色彩空间", False),
    ("Constant Preview", "常时预览", False),
    ("Continuous AF", "连续 AF", False),
    ("Delete Confirmation", "删除确认", False),
    ("Dial Set.", "拨盘设置", False),
    ("Diffraction Compensation", "衍射补偿", False),
    ("Expo.Meter", "曝光计", False),
    ("Exposure Comp. Reset", "曝光补偿重置", False),
    ("Exposure Mode", "曝光模式", False),
    ("Extended ISO", "扩展 ISO", False),
    ("Eye Sensor", "眼传感器", False),
    ("File Number Reset", "文件编号重置", False),
    ("Filter Settings", "滤镜设置", False),
    ("Firmware Version", "固件版本", False),
    ("Flash Setting", "闪光灯设置", False),
    ("Flicker Decrease (Video)", "闪烁抑制（视频）", False),
    ("Fn Button Set", "Fn 按钮设置", False),
    ("Focus Mode", "对焦模式", False),
    ("Focus Peaking", "峰值对焦", False),
    ("Focus/Shutter Priority", "对焦/快门优先", False),
    ("HDMI Connection", "HDMI 连接", False),
    ("Half-Press Shutter", "半按快门", False),
    ("Histogram", "直方图", False),
    ("ISO Increments", "ISO 步进", False),
    ("ISO Sensitivity (photo)", "ISO 感光度（照片）", False),
    ("Image Stabilizer", "图像稳定器", False),
    ("Lens / Others", "镜头 / 其他", False),
    ("Level Gauge Adjust.", "水平仪调整", False),
    ("Live Cropping", "实时裁切", False),
    ("MF Assist", "MF 辅助", False),
    ("MF Guide", "MF 引导", False),
    ("Menu Background", "菜单背景", False),
    ("Menu Information", "菜单信息", False),
    ("Menu Resume", "菜单恢复", False),
    ("Metering Mode", "测光模式", False),
    ("Monitor / Display", "监视器 / 显示", False),
    ("Monitor / Display (Photo)", "监视器 / 显示（照片）", False),
    ("Monitor / Display (Video)", "监视器 / 显示（视频）", False),
    ("Monitor Backlight", "监视器背光", False),
    ("Monitor Frame Rate", "监视器帧率", False),
    ("Monitor Settings", "监视器设置", False),
    ("Monochrome Live View", "黑白实时取景", False),
    ("Photo Grid Line", "照片网格线", False),
    ("Photo Style", "照片风格", False),
    ("Picture Quality", "图像质量", False),
    ("Picture Size", "图像尺寸", False),
    ("Picture Sort", "图像排序", False),
    ("Pinpoint AF Setting", "精确定点 AF 设置", True),
    ("Pixel Refresh", "像素刷新", False),
    ("Power Save Mode", "省电模式", False),
    ("Power Zoom Lens", "电动变焦镜头", False),
    ("Protect", "保护", False),
    ("Q.MENU Settings", "Q.MENU 设置", False),
    ("Quick AF", "快速 AF", False),
    ("RAW Processing", "RAW 处理", False),
    ("Rating", "评分", False),
    ("Rec Quality", "录制质量", False),
    ("Rec. File Format", "录制文件格式", False),
    ("Red-Eye Removal", "红眼消除", False),
    ("Resize", "调整尺寸", False),
    ("Rotate", "旋转", False),
    ("Rotate Disp.", "旋转显示", False),
    ("Save to Custom Mode", "保存到自定义模式", False),
    ("Self Timer", "自拍定时", False),
    ("Sensor Cleaning", "传感器清洁", False),
    ("Shutter AF", "快门 AF", False),
    ("Shutter Delay", "快门延迟", False),
    ("Silent Mode", "静音模式", False),
    ("Slide Show", "幻灯片播放", False),
    ("Sound Rec Level Adj.", "录音电平调整", False),
    ("Sound Rec Level Disp.", "录音电平显示", False),
    ("Stop Motion Video", "定格动画", False),
    ("Time Lapse Video", "延时视频", False),
    ("Time Lapse/Animation", "延时/动画", False),
    ("Min. shutter speed", "最低快门速度", False),
    ("Apply each film's characteristic white balance shift", "在 LUT 之前应用每种胶片特有的白平衡偏移（暖度/色调），以免自动白平衡将其抵消", False),
]),
]

def resolve(lines, key):
    exact = [l for l in lines if l == key]
    if len(exact) == 1: return exact[0]
    if len(exact) > 1: raise SystemExit('duplicate English line in en.txt: %r' % key)
    hits = [l for l in lines if key in l]
    if len(hits) == 1: return hits[0]
    if not hits: raise SystemExit('no English line contains %r' % key)
    raise SystemExit('ambiguous key %r matches %d lines: %r' % (key, len(hits), hits[:4]))

def main():
    lines = english_lines()
    seen, rows, missing = {}, [], []
    for group, entries in GROUPS:
        out = []
        for key, zh, unsure in entries:
            try: en = resolve(lines, key)
            except SystemExit as e: missing.append(str(e)); continue
            if en in seen: raise SystemExit('duplicate translation for %r' % en)
            seen[en] = zh
            if '\n' in zh: raise SystemExit('translation contains newline: %r' % en)
            out.append((en, zh, unsure))
        rows.append((group, out))
    if missing:
        raise SystemExit('unresolved keys:\n  ' + '\n  '.join(missing))
    chars = set(''.join(zh for _, e in rows for _, zh, _ in e))
    bad = sorted(c for c in chars if ord(c) >= 0x100 and not (0x3000 <= ord(c) <= 0x303f or 0x3400 <= ord(c) <= 0x4dbf
                 or 0x4e00 <= ord(c) <= 0x9fff or 0xff00 <= ord(c) <= 0xffef or 0x20000 <= ord(c) <= 0x2fa1f))
    print('resolved %d strings, %d unique characters, %d non-ASCII outside CJK: %r' % (len(seen), len(chars), len(bad), bad))
    if bad: raise SystemExit('translation uses characters outside the CJK fallback ranges: %r' % bad)
    if '--check' in sys.argv:
        return
    with open(OUT, 'w', encoding='utf-8', newline='\n') as f:
        f.write("# Simplified Chinese (zh-CN) for NOVA on the GX9 port -- ledger T141.\n")
        f.write("# English source: lang/en.txt, copied byte-for-byte from repo/developer/lang/en.txt (2026-12-06).\n")
        f.write("# Scope: the Interface page + common menu labels. Help lines outside that page stay English (partial).\n")
        f.write("# Lines marked '=?' are shipped but flagged uncertain by mklang.py.\n")
        f.write("@code zh\n@name 简体中文\n@status partial\n")
        for group, entries in rows:
            f.write('\n# %s\n' % group)
            for en, zh, unsure in entries:
                f.write(en + '\n' + ('=? ' if unsure else '= ') + zh + '\n')
    print('wrote %s (%d strings, %d bytes)' % (OUT, len(seen), os.path.getsize(OUT)))

if __name__ == '__main__':
    main()
