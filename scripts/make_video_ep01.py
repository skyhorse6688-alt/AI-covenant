# -*- coding: utf-8 -*-
"""Generate EP01 vertical Vibe-knowledge video (1080x1920) locally: PIL scenes + edge-tts + ffmpeg."""
import os, subprocess, sys, math, wave, struct
from PIL import Image, ImageDraw, ImageFont
import numpy as np

sys.stdout.reconfigure(encoding="utf-8")
WORK = r"C:\Users\Administrator\AppData\Local\Temp\opencode\ep01"
os.makedirs(WORK, exist_ok=True)

W, H = 1080, 1920
BG = (243, 238, 227)
CARD = (251, 248, 240)
CARD2 = (234, 226, 209)
LINE = (208, 198, 176)
INK = (27, 36, 34)
MUTED = (95, 107, 100)
GREEN = (14, 74, 59)
BLUE = (29, 79, 121)
RED = (157, 43, 34)
GOLD = (138, 90, 0)
WHITE = (255, 255, 255)

F_REG = r"C:\Windows\Fonts\msyh.ttc"
F_BOLD = r"C:\Windows\Fonts\msyhbd.ttc"

def font(size, bold=True):
    return ImageFont.truetype(F_BOLD if bold else F_REG, size)

def wrap(draw, text, f, max_w):
    lines, cur = [], ""
    for ch in text:
        if ch == "\n":
            lines.append(cur); cur = ""; continue
        if draw.textlength(cur + ch, font=f) > max_w and cur:
            lines.append(cur); cur = ch
        else:
            cur += ch
    if cur: lines.append(cur)
    return lines

def draw_wrap(draw, text, f, x, y, max_w, fill, line_h, align="left", center_x=None):
    lines = wrap(draw, text, f, max_w)
    for ln in lines:
        if align == "center":
            w = draw.textlength(ln, font=f)
            draw.text((x - w / 2, y), ln, font=f, fill=fill)
        else:
            draw.text((x, y), ln, font=f, fill=fill)
        y += line_h
    return y

def base(idx, chip_txt, narrative, total=12):
    img = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(img)
    # top bar + progress
    d.rectangle([0, 0, W, 12], fill=GREEN)
    d.text((64, 52), "AI 约法 · AI 观察", font=font(34), fill=GREEN)
    ep = "EP.01"
    tw = d.textlength(ep, font=font(30))
    d.text((W - 64 - tw, 56), ep, font=font(30), fill=MUTED)
    d.rounded_rectangle([64, 122, W - 64, 132], radius=5, fill=CARD2)
    filled = int((W - 128) * idx / total)
    if filled > 10:
        d.rounded_rectangle([64, 122, 64 + filled, 132], radius=5, fill=GREEN)
    # chip
    cf = font(26)
    cw = d.textlength(chip_txt, font=cf) + 44
    d.rounded_rectangle([64, 178, 64 + cw, 232], radius=27, fill=GREEN)
    d.text((64 + 22, 190), chip_txt, font=cf, fill=WHITE)
    # subtitle box
    box_y0 = 1548
    d.rounded_rectangle([48, box_y0, W - 44, 1806], radius=22, fill=(20, 30, 34))
    sf = font(38, bold=False)
    lines = wrap(d, narrative, sf, W - 150)
    line_h = 56
    total_h = len(lines) * line_h
    yy = box_y0 + (258 - total_h) // 2 - 4
    for ln in lines:
        w = d.textlength(ln, font=sf)
        d.text(((W - w) / 2, yy), ln, font=sf, fill=(245, 248, 250))
        yy += line_h
    # footer
    d.text((64, 1846), "aicovenant.top/check.html", font=font(28), fill=BLUE)
    note = "线索 ≠ 定论"
    nw = d.textlength(note, font=font(28))
    d.text((W - 64 - nw, 1846), note, font=font(28), fill=MUTED)
    return img, d

def pill(d, x, y, text, f, bg, fg, padx=22, pady=10, outline=None):
    w = d.textlength(text, font=f) + padx * 2
    h = f.size + pady * 2
    d.rounded_rectangle([x, y, x + w, y + h], radius=h // 2, fill=bg, outline=outline, width=2)
    d.text((x + padx, y + pady - 2), text, font=f, fill=fg)
    return w

def draw_check(d, cx, cy, r, color):
    d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=color)
    d.line([(cx - r*0.5, cy), (cx - r*0.12, cy + r*0.4), (cx + r*0.55, cy - r*0.38)], fill=WHITE, width=8, joint="curve")

def draw_cross(d, cx, cy, r, color):
    d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=color)
    o = r * 0.42
    d.line([(cx - o, cy - o), (cx + o, cy + o)], fill=WHITE, width=8)
    d.line([(cx - o, cy + o), (cx + o, cy - o)], fill=WHITE, width=8)

BEATS = [
    # (chip, narrative, draw_fn key)
    ("钩子 · 同一道题",
     "同一道题，英文提问，二十三秒满分；换成中文，连错四次。你的 AI，是不是也变笨了？", "hook"),
    ("2026.12 · 全网降智？",
     "十二月二十一号，GPT-6.3 Astra 重置后，知乎一个问题冲到一百五十九万热度；二十三号，又有人爆料 Claude 对中文降智。全网都在问：AI 怎么集体变笨了？", "hot"),
    ("先别急着骂",
     "先别急着骂，也别急着续费。单次测试，往往分不清五层原因——你看到的变笨，可能根本不是模型本身变笨。", "wait"),
    ("变笨的 5 层原因 · 上",
     "第一层，题目和上下文漂移：提示词差一个字、聊天太长，答案就不一样。第二层，设置漂移：推理档位、回复长度、搜索开关被改动。", "layers12"),
    ("变笨的 5 层原因 · 下",
     "第三层，路由漂移：你以为在用 A，后台可能换成 B 或更便宜的小模型。第四层，服务容量：晚高峰、四二九、超时——慢，和笨，是两回事。第五层，才是模型或产品真的回退了。", "layers35"),
    ("关键 · 线索 ≠ 证据",
     "问题在于：大多数人看了一眼答案就下结论。可单次回答，可能是随机、可能是网络、可能是上下文太长。单次测试，只是线索，不是证据。", "clue"),
    ("社区 6 种检测法 · 1–3",
     "于是社区发明了六种检测法：糖果题，参考答案二十一；画一只骑自行车的鹈鹕，看手活；还有最不靠谱的大狗叫。", "methods13"),
    ("社区 6 种检测法 · 4–6",
     "第四种，数字指纹：对照参考库，看背后到底是谁。第五种，Persistent 报错：一个请求，看模型支不支持。第六种，对照法：开新会话、查用量条、看响应里的模型字段。", "methods46"),
    ("三个排查原则",
     "记住三个原则。第一，固定题集，重复测三到五次，别拿一次结果定生死。第二，先开新会话对照：新会话正常，说明是聊太久了。第三，查模型、查推理档位、查使用渠道——第三方中转和共享号，最容易掉包。", "rules3"),
    ("记录 → 复测 → 存证",
     "按判定清单复测还是不对？把日期、模型名、渠道、原始回答截图记下来，用举报模板存证。线索交给平台，也可以交给 AI 约法。", "evidence"),
    ("AI 约法 · 权利第一条",
     "这就是为什么要有 AI 约法。AI 权利第一条：不暗降智——模型、推理、额度、路由变了，要能说清楚。还有不冒充人、动我数据前先问、花钱删数据要二次确认、AI 生成要标识、能申诉、数据能带走、规则不能偷偷改。", "rights"),
    ("现在就去测一测",
     "别光听热搜，测一测你自己的 AI。打开 aicovenant.top，点 AI 降智自检，十道题，三分钟出结果。测完，来签一份 AI 公约——签一份 AI 公约，给 AI 一个身份证。", "cta"),
]

def draw_scene(idx, key, chip, narrative):
    img, d = base(idx, chip, narrative)
    if key == "hook":
        d.text((72, 290), "同一道题", font=font(96), fill=INK)
        # green card
        d.rounded_rectangle([64, 450, W - 64, 690], radius=28, fill=(231, 241, 236), outline=(156, 199, 184), width=3)
        draw_check(d, 150, 570, 52, GREEN)
        d.text((236, 486), "英文提问", font=font(42), fill=MUTED)
        d.text((236, 548), "23 秒 · 满分", font=font(82), fill=GREEN)
        # red card
        d.rounded_rectangle([64, 730, W - 64, 970], radius=28, fill=(246, 230, 228), outline=(217, 164, 159), width=3)
        draw_cross(d, 150, 850, 52, RED)
        d.text((236, 766), "中文提问", font=font(42), fill=MUTED)
        d.text((236, 828), "连错 4 次", font=font(82), fill=RED)
        d.text((72, 1060), "你的 AI，也变笨了吗？", font=font(76), fill=INK)
        d.text((72, 1180), "先别急着骂，也别急着续费 —— 一条视频拆清", font=font(38, False), fill=MUTED)
    elif key == "hot":
        d.text((72, 290), "2026.12", font=font(120), fill=GREEN)
        d.text((72, 440), "又一次「全网降智」", font=font(76), fill=INK)
        d.rounded_rectangle([64, 590, W - 64, 830], radius=26, fill=CARD, outline=LINE, width=3)
        d.text((100, 620), "12.21", font=font(56), fill=RED)
        d.text((100, 700), "GPT-6.3 Astra 重置后", font=font(44, False), fill=INK)
        d.text((100, 756), "知乎问题 159 万热度", font=font(40, False), fill=MUTED)
        d.rounded_rectangle([64, 870, W - 64, 1110], radius=26, fill=CARD, outline=LINE, width=3)
        d.text((100, 900), "12.23", font=font(56), fill=RED)
        d.text((100, 980), "Claude 被曝对中文降智", font=font(44, False), fill=INK)
        d.text((100, 1036), "据 36 氪 等公开报道", font=font(36, False), fill=MUTED)
        d.text((72, 1180), "到底是错觉，还是真的？", font=font(64), fill=INK)
        d.text((72, 1280), "（以下仅为公开报道与社区讨论，线索 ≠ 定论）", font=font(32, False), fill=MUTED)
    elif key == "wait":
        d.text((72, 310), "先别急着骂", font=font(104), fill=INK)
        d.text((72, 450), "也别急着续费", font=font(104), fill=RED)
        d.text((72, 640), "你觉得 AI 变笨，可能不是模型本身变笨，", font=font(44, False), fill=MUTED)
        d.text((72, 706), "而是 5 层原因叠在一起：", font=font(44, False), fill=MUTED)
        y = 820
        for i, (t, c) in enumerate([("题目 / 上下文", GREEN), ("设置", GREEN), ("路由", GOLD), ("服务容量", GOLD), ("模型回退", RED)]):
            d.rounded_rectangle([64, y, W - 64, y + 112], radius=20, fill=CARD, outline=LINE, width=2)
            d.rounded_rectangle([64, y, 150, y + 112], radius=20, fill=c)
            d.text((88, y + 30), f"0{i+1}", font=font(40), fill=WHITE)
            d.text((186, y + 28), t, font=font(50), fill=INK)
            y += 132
    elif key in ("layers12", "layers35"):
        hl = {0, 1} if key == "layers12" else {2, 3, 4}
        rows = [("题目 / 上下文漂移", "提示词差一个字、聊天太长"), ("设置漂移", "推理档位、回复长度、搜索开关"),
                ("路由漂移", "你以为在用 A，后台换成 B"), ("服务容量", "高峰、429、超时——慢≠笨"),
                ("模型 / 产品回退", "控制前四项后仍持续变差")]
        y = 320
        for i, (t, sub) in enumerate(rows):
            on = i in hl
            bg = GREEN if (on and i < 4) else (RED if (on and i == 4) else (233, 226, 211))
            fg = WHITE if on else MUTED
            d.rounded_rectangle([64, y, W - 64, y + 196], radius=26, fill=bg)
            d.text((100, y + 34), f"0{i+1}", font=font(54), fill=fg)
            d.text((220, y + 32), t, font=font(54), fill=fg)
            d.text((220, y + 112), sub, font=font(38, False), fill=fg)
            y += 222
    elif key == "clue":
        d.text((72, 300), "单次测试", font=font(110), fill=INK)
        d.text((72, 450), "≠ 证据", font=font(150), fill=RED)
        pills = ["可能是随机", "可能是网络", "可能是上下文太长"]
        y = 720
        for p in pills:
            d.rounded_rectangle([64, y, W - 64, y + 120], radius=22, fill=CARD, outline=LINE, width=3)
            d.text((110, y + 32), p, font=font(48, False), fill=INK)
            y += 144
        d.text((72, 1210), "单次答错，不能给任何模型定性。", font=font(52), fill=INK)
        d.text((72, 1300), "线索 ≠ 定论", font=font(64), fill=GREEN)
    elif key in ("methods13", "methods46"):
        items = [("01", "糖果题", "参考答案 21"), ("02", "鹈鹕骑车", "看手活：SVG 动画"),
                 ("03", "大狗叫", "民间口癖 · 最不靠谱"), ("04", "数字指纹", "对照参考库看是谁"),
                 ("05", "Persistent 报错", "一个请求识别模型"), ("06", "对照法", "新会话/用量条/model")]
        hl = {0, 1, 2} if key == "methods13" else {3, 4, 5}
        for i, (num, t, sub) in enumerate(items):
            col, row = i % 2, i // 2
            x0 = 64 + col * 492
            y0 = 330 + row * 380
            on = i in hl
            d.rounded_rectangle([x0, y0, x0 + 460, y0 + 340], radius=26,
                                fill=(GREEN if on else CARD), outline=(GREEN if on else LINE), width=3)
            d.text((x0 + 28, y0 + 26), num, font=font(44), fill=(WHITE if on else MUTED))
            d.text((x0 + 28, y0 + 106), t, font=font(48), fill=(WHITE if on else INK))
            draw_wrap(d, sub, font(32, False), x0 + 28, y0 + 194, 404, (WHITE if on else MUTED), 44)
    elif key == "rules3":
        rules = [("①", "固定题集", "重复测 3–5 次，别拿一次结果定生死"),
                 ("②", "先开新会话对照", "新会话正常 → 多半是上下文太长"),
                 ("③", "查模型 · 档位 · 渠道", "API 看 model 字段；中转/共享号最易掉包")]
        y = 340
        for sym, t, sub in rules:
            d.rounded_rectangle([64, y, W - 64, y + 310], radius=28, fill=CARD, outline=LINE, width=3)
            d.ellipse([100, y + 44, 196, y + 140], fill=GREEN)
            d.text((128, y + 62), sym, font=font(52), fill=WHITE)
            d.text((232, y + 42), t, font=font(56), fill=INK)
            draw_wrap(d, sub, font(38, False), 232, y + 140, W - 340, MUTED, 54)
            y += 350
    elif key == "evidence":
        d.text((72, 300), "记录 → 复测 → 存证", font=font(74), fill=INK)
        rows = ["日期 / 时间", "模型名与版本", "使用渠道（官方 / 中转）", "原始回答截图"]
        y = 450
        for r in rows:
            d.rounded_rectangle([64, y, W - 64, y + 118], radius=20, fill=CARD, outline=LINE, width=2)
            d.rectangle([92, y + 40, 122, y + 70], outline=GREEN, width=4)
            d.text((150, y + 30), r, font=font(46, False), fill=INK)
            y += 144
        f = font(40)
        pill(d, 64, 1110, "判定清单：怎么复测", f, (231, 241, 236), GREEN, outline=(156, 199, 184))
        pill(d, 64, 1210, "举报模板：怎么存证", f, (246, 230, 228), RED, outline=(217, 164, 159))
        d.text((72, 1350), "线索交给平台，也可以交给《AI 约法》", font=font(44, False), fill=MUTED)
    elif key == "rights":
        d.text((72, 280), "AI 权利十条", font=font(90), fill=GREEN)
        d.text((72, 392), "第一条，也是最贵的一条：", font=font(40, False), fill=MUTED)
        d.rounded_rectangle([64, 458, W - 64, 660], radius=28, fill=GREEN)
        d.text((104, 488), "01  不暗降智", font=font(88), fill=WHITE)
        d.text((104, 598), "模型 · 推理 · 额度 · 路由变了，要说清楚", font=font(36, False), fill=(214, 236, 229))
        rights = ["不冒充人", "动我数据前先问", "花钱/删数据要确认", "AI 生成要标识", "出问题能申诉",
                  "数据能带走", "规则不能偷偷改", "不被当筹码", "责任有人担"]
        for i, r in enumerate(rights):
            col, row = i % 2, i // 2
            x0 = 64 + col * 492
            y0 = 710 + row * 172
            d.rounded_rectangle([x0, y0, x0 + 460, y0 + 140], radius=20, fill=CARD, outline=LINE, width=2)
            d.text((x0 + 24, y0 + 44), f"{i+2:02d}", font=font(34), fill=GOLD)
            d.text((x0 + 96, y0 + 38), r, font=font(42), fill=INK)
    elif key == "cta":
        d.text((72, 310), "别光听热搜", font=font(92), fill=INK)
        d.text((72, 440), "测一测你的 AI", font=font(112), fill=GREEN)
        d.rounded_rectangle([64, 640, W - 64, 940], radius=30, fill=(20, 30, 34))
        d.text((104, 690), "打开网站 → 点「AI 降智自检」", font=font(42, False), fill=(230, 238, 244))
        d.text((104, 770), "aicovenant.top/check.html", font=font(56), fill=(94, 234, 212))
        d.text((104, 860), "10 道题 · 3 分钟 · 可下载结果卡", font=font(38, False), fill=(185, 200, 214))
        d.rounded_rectangle([64, 1020, W - 64, 1216], radius=28, fill=CARD, outline=LINE, width=3)
        d.text((104, 1056), "测完，来签一份 AI 公约", font=font(56), fill=INK)
        d.text((104, 1142), "签一份 AI 公约，给 AI 一个身份证。", font=font(38, False), fill=MUTED)
        d.text((72, 1320), "线索 ≠ 定论 · 本片不构成对任何厂商的鉴定", font=font(32, False), fill=MUTED)
    return img

def synth_bgm(path, dur, sr=44100):
    n = int(dur * sr) + sr
    t = np.arange(n) / sr
    # warm pad: D major-ish / D minor add9 slowly changing chords
    chords = [(146.83, 220.0, 293.66), (130.81, 196.0, 261.63), (164.81, 246.94, 329.63), (146.83, 220.0, 293.66)]
    y = np.zeros(n, dtype=np.float64)
    seg = dur / 4.0
    for i, ch in enumerate(chords):
        start = int(i * seg * sr); end = min(n, int((i + 1.6) * seg * sr))
        tt = t[start:end] - t[start]
        env = np.minimum(tt / 1.5, 1.0) * np.minimum((t[end-1] - t[start:end]) / 1.5 + 0.05, 1.0)
        part = np.zeros_like(tt)
        for f in ch:
            part += np.sin(2 * np.pi * f * tt) * 0.5 + np.sin(2 * np.pi * f * 0.5 * tt) * 0.25
        y[start:end] += part * env
    y *= 0.055
    # gentle arpeggio plucks (every 2s)
    for k in range(int(dur) // 2 + 1):
        f = [293.66, 440.0, 293.66, 329.63, 392.0, 293.66][k % 6]
        s = int((k * 2.0 + 0.3) * sr); ln = int(0.6 * sr)
        if s + ln < n:
            tt = np.arange(ln) / sr
            y[s:s+ln] += np.sin(2 * np.pi * f * tt) * np.exp(-tt * 6) * 0.05
    # fade in/out
    y[:sr] *= np.linspace(0, 1, sr)
    y[-2*sr:] *= np.linspace(1, 0, 2*sr)
    data = (np.clip(y, -1, 1) * 32767).astype(np.int16)
    with wave.open(path, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(sr)
        w.writeframes(data.tobytes())

def run(cmd):
    r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="ignore")
    if r.returncode != 0:
        print("CMD FAILED:", " ".join(cmd)[:300]); print(r.stderr[-800:]); sys.exit(1)
    return r

def main():
    voice = "zh-CN-YunxiNeural"
    rate = "+12%"
    clips = []
    total = len(BEATS)
    for i, (chip, narr, key) in enumerate(BEATS, 1):
        img = draw_scene(i, key, chip, narr)
        img_path = os.path.join(WORK, f"b{i:02d}.png")
        img.save(img_path)
        mp3 = os.path.join(WORK, f"b{i:02d}.mp3")
        if not os.path.exists(mp3) or os.path.getsize(mp3) < 1000:
            run(["edge-tts", "--voice", voice, f"--rate={rate}", "--text", narr, "--write-media", mp3])
        r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", mp3], capture_output=True, text=True)
        adur = float(r.stdout.strip() or 3.0)
        dur = round(adur + 0.75, 2)
        out = os.path.join(WORK, f"b{i:02d}.mp4")
        vf = f"scale={W}:{H},format=yuv420p,fade=t=in:st=0:d=0.15,fade=t=out:st={dur-0.15:.2f}:d=0.15"
        af = f"adelay=220|220,apad"
        run(["ffmpeg", "-y", "-loop", "1", "-framerate", "30", "-i", img_path, "-i", mp3,
             "-filter_complex", f"[1:a]{af}[a];[0:v]{vf}[v]", "-map", "[v]", "-map", "[a]",
             "-t", str(dur), "-r", "30", "-c:v", "libx264", "-preset", "medium", "-crf", "19",
             "-c:a", "aac", "-b:a", "160k", "-ar", "44100", "-pix_fmt", "yuv420p", out])
        clips.append(out)
        print(f"beat {i}/{total} {key} audio={adur:.2f}s dur={dur}s", flush=True)
    lst = os.path.join(WORK, "list.txt")
    with open(lst, "w", encoding="utf-8") as f:
        for c in clips:
            f.write("file '" + c.replace("\\", "/") + "'\n")
    concat = os.path.join(WORK, "concat.mp4")
    run(["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", lst, "-c", "copy", concat])
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", concat], capture_output=True, text=True)
    tdur = float(r.stdout.strip())
    bgm = os.path.join(WORK, "bgm.wav")
    synth_bgm(bgm, tdur)
    final = os.path.join(WORK, "ep01.mp4")
    run(["ffmpeg", "-y", "-i", concat, "-i", bgm, "-filter_complex",
         "[1:a]volume=0.55[b];[0:a]volume=1.6[a];[a][b]amix=inputs=2:duration=first:dropout_transition=0,alimiter=limit=0.95[am]",
         "-map", "0:v", "-map", "[am]", "-c:v", "copy", "-c:a", "aac", "-b:a", "160k", "-shortest", "-movflags", "+faststart", final])
    # poster from beat 1 image
    poster = os.path.join(WORK, "ep01_poster.jpg")
    Image.open(os.path.join(WORK, "b01.png")).convert("RGB").save(poster, quality=90)
    print("FINAL", final, os.path.getsize(final), "bytes; total dur", tdur)

if __name__ == "__main__":
    main()
