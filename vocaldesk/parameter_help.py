"""按听到的问题查找调音参数。"""
from html import escape

from PyQt6.QtWidgets import QDialog, QDialogButtonBox, QTabWidget, QTextBrowser, QVBoxLayout

from .settings import (EFFECT_LABELS, EQ_HINTS, GRAPHICAL_HINTS, ONE_CLICK_MASTER_HINT,
                       PITCH_HINTS, RACK_LABELS, RACK_MASTER_HINT, REFERENCE_HINT, SPECS)


def show_parameter_help(parent, reverb_hint):
    basic = [(spec.label, spec.hint) for spec in SPECS]
    basic[7] = (basic[7][0], reverb_hint)
    sections = (
        ("先调哪个", (
            ("有嗡嗡的底噪", "底下是持续的风扇声，试「降噪」。像桌子或麦克风在震，试调高「高通滤波」。"),
            ("某个字突然砰一声", "像一口气喷到麦克风时，试「录音室」里的「喷麦抑制」。如果是 s、sh 的尖声，试「去齿音」。"),
            ("听不清歌词", "先减一点「混响干湿比」或加一点「清晰」。只有混上伴奏才听不清时，试调高「人声增益」。"),
            ("嘶声很刺耳", "先加一点「去齿音」。调亮后才开始刺耳，可以先回调「空气」或「高频激励」。"),
            ("声音闷或太薄", "蒙、闷的时候试减一点「厚度」。声音单薄时加一点厚度，或把「高通滤波」调低。"),
            ("一会儿太响，一会儿听不见", "只几个字突然很响，试加一点「压缩力度」。整句忽大忽小，试「人声音量自动化」。"),
            ("房间回声太重", "把「混响干湿比」调低。想让声音离你远一点、有空间感时再加。"),
            ("有几处跑调", "整首轻微跑调可以试「自动纠正跑调」。只想改一两个字，用「图形化修音」定位到那一句。"),
            ("人声和伴奏合不上", "进入「图形化修音」，按「智能对齐」后合听。唱早了就把音符往右拖，唱晚了就往左拖。"),
        )),
        ("基础与音准", (*PITCH_HINTS, *basic)),
        ("进阶效果", EFFECT_LABELS),
        ("录音室", (*RACK_LABELS.values(), *EQ_HINTS, ("智能母带", RACK_MASTER_HINT),
                 ("旁通本页", "勾选可暂时关闭「录音室」的效果，方便试听前后差别。取消勾选即可恢复。"))),
        ("画布与成品", (*GRAPHICAL_HINTS, ("节奏对齐力度", "先试 60%，再点「智能对齐」。想保留更多自由节奏就调低，再点一次。手动调过的起音会保留。"),
                  ("参考匹配", REFERENCE_HINT),
                  ("一键母带", ONE_CLICK_MASTER_HINT))),
    )
    dialog = QDialog(parent)
    dialog.setWindowTitle("该调哪个？")
    dialog.resize(650, 540)
    layout = QVBoxLayout(dialog)
    tabs = QTabWidget()
    layout.addWidget(tabs, 1)
    for title, entries in sections:
        page = QTextBrowser()
        intro = "<p>先选一个预设。每次只动一项，调完点「试听人声」，听完再决定要不要继续调。</p>" if title == "先调哪个" else ""
        items = "".join(f"<p><b>{escape(name)}</b><br>{escape(hint)}</p>" for name, hint in entries)
        page.setHtml(intro + items)
        tabs.addTab(page, title)
    close = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
    close.button(QDialogButtonBox.StandardButton.Close).setText("关闭")
    close.rejected.connect(dialog.reject)
    layout.addWidget(close)
    dialog.exec()
