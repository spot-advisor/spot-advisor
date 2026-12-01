"""Typeset the approved report over the supplied ImageGen artwork (Pillow and EN/CJK fonts)."""

import argparse
from pathlib import Path
import sys

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from eval.peer251.quick_report import DEFAULT, readme_view

ASSETS = ROOT / "docs/assets"
INK, MUTED, GREEN = "#102a32", "#455b60", "#00604e"
PAPER, LIGHT, MINT = "#fcf8eb", "#d7e6df", "#a3f0cb"
LABELS = {
    "en": ["Spot Advisor", "Oracle", "PAL", "Full history", "Second Opinion¹", "Astra only"],
    "zh-CN": ["Spot Advisor", "Oracle", "PAL", "完整历史咨询", "Second Opinion¹", "Astra 独立执行"],
}


def render(lang, regular, bold, rows):
    en = lang == "en"
    def tr(a, b):
        return a if en else b

    def label(draw, x, y, text, size, color=INK, heavy=False, right=False):
        font = ImageFont.truetype(str(bold if heavy else regular), size)
        draw.text((x, y), text, font=font, fill=color, anchor="rm" if right else "lm")

    header = Image.open(ASSETS / "readme-signal.webp").convert("RGB")
    def canvas(height, title, sub):
        im = Image.new("RGB", (1120, height), PAPER)
        im.paste(header.resize((1120, 160), Image.Resampling.LANCZOS), (0, 0))
        draw = ImageDraw.Draw(im)
        label(draw, 40, 32, "SPOT ADVISOR    /    2.5.1 RC", 20, MINT, True)
        label(draw, 40, 80, title, 43, "white", True)
        label(draw, 40, 130, sub, 23, "#dae3e7")
        return im, draw

    im, draw = canvas(735, tr("Six ways to fix the same bug", "同一个修复任务，六种做法"),
                      tr("more-itertools   /   one run per workflow", "more-itertools   /   每种方式各一次"))
    cols = (40, 630, 902, 1078)
    for i, name in enumerate((tr("Workflow", "工作流"), tr("Total USD", "总费用 USD"),
                              tr("Frontier tokens", "前沿模型 tokens"), tr("Tests", "测试"))):
        label(draw, cols[i], 198, name, 25, MUTED, True, i > 0)
    for index, (name, row) in enumerate(zip(LABELS[lang], rows, strict=True)):
        y = 253 + index * 66
        if index == 0:
            draw.rounded_rectangle((23, y-28, 1096, y+30), radius=8, fill="#def2e4")
        else:
            draw.line((40, y-32, 1078, y-32), fill=LIGHT, width=2)
        for i, value in enumerate((name, f"${row['total_usd']:.7f}", f"{row['frontier_tokens']:,}",
                                   f"{row['tests_passed']}/12")):
            label(draw, cols[i], y, value, 32, GREEN if index == 0 else INK, index == 0, i > 0)
    draw.line((40, 621, 1078, 621), fill=LIGHT, width=2)
    label(draw, 40, 655, tr("USD includes all calls. Frontier tokens count Astra input and output.",
                              "费用包含全部调用。前沿模型 tokens 统计 Astra 的输入与输出。"), 23)
    label(draw, 40, 698, tr("¹ Review counterpart only. The five assisted runs each required a consultation.",
                              "¹ 仅 Second Opinion 审查环节。五个顾问组均要求咨询一次。"), 22, MUTED)
    im.save(ASSETS / f"readme-comparison.{lang}.png", optimize=True)

    spot, _, pal = rows[:3]
    slides = [
        (tr("When the search stalls", "搜索卡住时"), tr("Search example", "搜索场景示例"),
         [(tr("After two searches", "两次搜索之后"), tr("The same evidence is still missing.", "关键证据仍然缺失。")),
          (tr("One focused question", "问一个具体问题"), tr("Which source or query could settle it?", "哪个来源或哪组关键词能验证它？"))],
         tr("The executor tries the next step and checks the source.", "执行模型尝试下一步，再核实来源。")),
        (tr("One question. A check you can run.", "一次咨询，给出可运行的检查"), tr("Recorded repair advice", "修复任务的真实咨询"),
         [(tr("Decision", "判断"), tr("A falsey callable is still a supplied key.", "即使布尔值为假，可调用对象仍是有效的 key。")),
          (tr("Verify", "验证"), tr("On [1, 2], compare the supplied key with None.", "用 [1, 2] 比较传入该 key 和传入 None 的结果。"))],
         tr("Spot advised the executor to check whether key is None.", "Spot 建议执行模型明确判断 key 是否为 None。")),
        (tr("What one repair cost", "完成这次修复花了多少"), tr("One pilot repair  /  API-equivalent USD", "一次修复试点  /  API 等价美元"),
         [("Spot Advisor", f"${spot['total_usd']:.7f}     ·     {spot['frontier_tokens']:,} Astra tokens"),
          ("PAL", f"${pal['total_usd']:.7f}     ·     {pal['frontier_tokens']:,} Astra tokens")],
         tr("Both passed 12/12 tests. See all six workflows in the table.", "两者均通过 12/12 项测试。六条路径详见对照表。"))
    ]
    frames = []
    for title, sub, items, footer in slides:
        im, draw = canvas(465, title, sub)
        for index, (key, value) in enumerate(items):
            y = 189 + index * 99
            label(draw, 40, y, key, 22, GREEN, True)
            label(draw, 40, y+41, value, 33, INK, True)
        draw.line((40, 385, 1078, 385), fill=LIGHT, width=2)
        label(draw, 40, 426, footer, 25, MUTED)
        frames.append(im.quantize(colors=192))
    frames[0].save(ASSETS / f"readme-highlights.{lang}.gif", save_all=True, append_images=frames[1:],
                   duration=4000, loop=0, disposal=2)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for lang in LABELS:
        parser.add_argument(f"--{lang}-fonts", type=Path, nargs=2, required=True, metavar=("REGULAR", "BOLD"))
    args = vars(parser.parse_args())
    rows = readme_view(DEFAULT)["rows"]
    for lang in LABELS:
        render(lang, *args[lang.replace("-", "_") + "_fonts"], rows)
