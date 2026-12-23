"""最小元素法：从课堂运输表到往年题，每次分配由剩余产销和单价计算。"""

from pathlib import Path
from typing import NamedTuple

import yaml
from manim import (
    LEFT, RIGHT, UP, Arrow, Circle, Create, DashedLine, FadeIn, FadeOut,
    Indicate, Line, MathTex, Rectangle, ReplacementTransform, RoundedRectangle,
    VGroup, smooth, squish_rate_func, there_and_back,
)

from core.math_viz import zb
from core.synced_scene import SyncedMathScene
from core.theme import SLATE_2026, Z, apply_theme, make_cn_label


INK = SLATE_2026.TEXT_PRIMARY
MUTED = "#AEBBC9"
GOLD = "#F3C778"
BLUE = "#72CDF6"
MINT = "#8EDBB9"
CORAL = "#FF9B8B"
RULE = "#495864"
DIM = "#65727D"
BG = SLATE_2026.BG
PANEL = 4.36
CELL_W = 1.47
CELL_H = 1.08
XS = [-4.69 + j * CELL_W for j in range(4)]
YS = [0.65 - i * CELL_H for i in range(3)]
SUPPLY_X = 1.10
DEMAND_Y = -2.49
PRICE_Y = 0.27


class Shipment(NamedTuple):
    row: int
    col: int
    price: int
    supply: int
    demand: int

    @property
    def amount(self):
        return min(self.supply, self.demand)


def least_cost(problem):
    """每轮选择余产、余需均为正的最低运价格。并列时按行列顺序取第一格。"""
    supply = problem["supply"].copy()
    demand = problem["demand"].copy()
    if sum(supply) != sum(demand):
        raise ValueError("请先用虚拟产地或销地平衡运输表")
    steps = []
    while sum(supply):
        price, i, j = min(
            (price, i, j)
            for i, row in enumerate(problem["costs"]) if supply[i] > 0
            for j, price in enumerate(row) if demand[j] > 0
        )
        step = Shipment(i, j, price, supply[i], demand[j])
        steps.append(step)
        supply[i] -= step.amount
        demand[j] -= step.amount
    return steps


def timing(start, end):
    return squish_rate_func(smooth, start, end)


def appear(item, start=0.10, end=0.30):
    return FadeIn(item, shift=0.055 * UP, rate_func=timing(start, end))


def leave(*items, start=0, end=0.13):
    return FadeOut(*items, rate_func=timing(start, end))


def draw(item, start=0.10, end=0.40):
    return Create(item, rate_func=timing(start, end))


def pulse(item, start, end, color=GOLD):
    return Indicate(item, color=color, scale_factor=1.23, rate_func=squish_rate_func(there_and_back, start, end))


def text(value, x, y, size=27, color=INK, bold=False):
    return make_cn_label(str(value), font_size=size, color=color, weight="BOLD" if bold else "NORMAL").move_to(zb(x, y))


def math(source, x, y, size=42, color=INK, max_width=4.48):
    obj = MathTex(source, font_size=size, color=color).set_z_index(Z.CARD_FG)
    if obj.width > max_width:
        obj.scale_to_fit_width(max_width)
    return obj.move_to(zb(x, y))


def line(x1, y1, x2, y2, color=RULE, weight=1.8):
    return Line(zb(x1, y1), zb(x2, y2), color=color, stroke_width=weight)


def badge(value, x, y, color=BLUE, radius=0.296):
    disk = Circle(radius=radius, stroke_width=2.7, color=color)
    disk.set_fill(color, opacity=0.13).move_to(zb(x, y))
    digit = text(value, x, y, size=29, color=color, bold=True)
    return VGroup(disk, digit).set_z_index(Z.OVERLAY)


def amount_at(i, j, value):
    return badge(value, XS[j] + 0.145, YS[i] - 0.075, BLUE if value else GOLD)


def focus(i, j, color=GOLD):
    box = RoundedRectangle(width=CELL_W - 0.08, height=CELL_H - 0.08, corner_radius=0.07)
    box.set_stroke(color, width=3).set_fill(color, opacity=0.105)
    return box.move_to(zb(XS[j], YS[i])).set_z_index(Z.REGION)


def band(x, y, w, h, color):
    return Rectangle(width=w, height=h, stroke_width=0, fill_color=color, fill_opacity=0.105).move_to(zb(x, y))


def stock_box(x, y):
    """一只货箱代表一吨。"""
    rim = RoundedRectangle(width=0.68, height=0.69, corner_radius=0.055, color=GOLD, stroke_width=3)
    rim.set_fill("#44382B", opacity=1)
    tape = Rectangle(width=0.15, height=0.24, color=GOLD, fill_opacity=0.78, stroke_width=0)
    tape.move_to(0.225 * UP)
    return VGroup(rim, tape, line(-0.22, -0.17, -0.01, -0.17, GOLD, 3)).move_to(zb(x, y)).set_z_index(Z.SAMPLER)


class TransportScene(SyncedMathScene):
    episode_id = "ep04_least_cost"

    def setup(self):
        super().setup()
        apply_theme(self, "slate_2026")
        src = Path(__file__).resolve().parents[1] / "specs" / f"{self.episode_id}.yaml"
        self.spec = yaml.safe_load(src.read_text(encoding="utf-8"))
        self.cues = {beat["id"]: beat for sc in self.spec["scenes"] for beat in sc["beats"]}

    def formula(self, cue, index, y, size=42, color=INK, x=PANEL):
        return math(self.cues[cue]["formulas"][index], x, y, size, color)

    def narrate(self, cue, *animations, pause=0.20):
        self.play_beat(
            cue, *animations, anim_run_time=0.91 * self.get_beat_duration(cue),
            breath_time=pause, note=self.cues[cue]["speech"],
        )

    def header(self, title, suffix=None):
        title_obj = text(title, 0, 2.57, 39, INK, True)
        title_obj.move_to(zb(-6.43, 2.57), aligned_edge=LEFT)
        if suffix:
            key = text(suffix, 0, 2.57, 25, MINT)
        else:
            key = VGroup(
                math("c_{ij}", 0, 0, 36, GOLD), text("单位运价", 0, 0, 23, MUTED),
                math("x_{ij}", 0, 0, 36, BLUE), text("圈内运量", 0, 0, 23, MUTED),
            ).arrange(RIGHT, buff=0.17)
            key[0:2].shift(0.25 * LEFT)
        key.move_to(zb(6.42, 2.57), aligned_edge=RIGHT)
        return VGroup(title_obj, key, line(-6.45, 2.01, 6.45, 2.01))


class FirstShipment(TransportScene):
    def construct(self):
        heading = self.header("最小元素法", "运输问题   /   求初始方案")
        source = text("工厂有 5 吨", -3.65, 1.16, 32, MINT, True)
        dest = text("商店要 1 吨", 3.66, 1.16, 32, BLUE, True)
        boxes = VGroup(*[stock_box(-5.39 + 0.87 * i, 0.04) for i in range(5)])
        slot = RoundedRectangle(width=0.88, height=0.88, color=BLUE, corner_radius=0.08, stroke_width=3)
        slot.move_to(zb(3.66, 0.04))
        arrow = Arrow(zb(-1.35, 0.04), zb(2.87, 0.04), buff=0, color=MUTED, stroke_width=3, tip_length=0.19)
        question = text("这趟最多运几吨？", 0, -1.70, 38, GOLD, True)
        self.add(heading, source)
        self.narrate(
            "stock", *[appear(box, i * 0.05, i * 0.05 + 0.11) for i, box in enumerate(boxes)],
            appear(dest, 0.29, 0.47), appear(slot, 0.37, 0.54), draw(arrow, 0.48, 0.76),
            appear(question, 0.67, 0.96),
        )
        result = self.formula("capacity", 0, -1.63, 55, GOLD, x=0)
        remaining = self.formula("capacity", 1, 1.16, 46, MINT, x=-3.65)
        self.narrate(
            "capacity", leave(question), appear(result, 0.10, 0.35),
            boxes[-1].animate(rate_func=timing(0, 0.46)).move_to(slot),
            leave(source, start=0.40, end=0.54), appear(remaining, 0.53, 0.77),
            VGroup(*boxes[:-1]).animate(rate_func=timing(0.47, 0.83)).shift(0.43 * RIGHT),
        )
        first = text("选哪条路线？", -3.20, 1.05, 33, INK, True)
        second = text("这趟运多少？", 3.20, 1.05, 33, INK, True)
        self.narrate(
            "rule", leave(dest, boxes, slot, arrow, remaining, result),
            draw(line(0, 1.48, 0, -2.18), 0.08, 0.32),
            appear(first, 0.09, 0.27), appear(self.formula("rule", 0, 0, 58, GOLD, x=-3.2), 0.26, 0.51),
            appear(text("找可用格里的最低单价", -3.2, -1.40, 30, GOLD), 0.41, 0.62),
            appear(second, 0.52, 0.69), appear(self.formula("rule", 1, 0, 48, BLUE, x=3.2), 0.64, 0.85),
            appear(text("剩余产量、需求取较小值", 3.2, -1.40, 29, BLUE), 0.78, 0.99), pause=1.2,
        )


class TableScene(TransportScene):
    """左侧运价表保持定位，右侧随每轮分配更新算式。"""

    def open_table(self, problem, title, *, completed=False):
        self.problem = self.spec["problems"][problem]
        self.steps = least_cost(self.problem)
        self.heading = self.header(title)
        self.right = VGroup()
        self.amounts = {}
        self.expired = set()
        self.prices = {}
        self.supply = []
        self.demand = []
        frame = VGroup(
            band(SUPPLY_X, -0.43, 1.20, 3.24, MINT),
            band(-2.485, DEMAND_Y, 5.88, 0.76, MINT),
            line(1.88, 1.76, 1.88, -2.79, RULE, 1.3),
            text("产 / 销", -5.97, 1.61, 21, MUTED),
            text("产量" if completed else "余产", SUPPLY_X, 1.61, 24, MINT),
            text("销量" if completed else "余需", -5.97, DEMAND_Y, 24, MINT),
        )
        for n in range(5):
            x = XS[0] - CELL_W / 2 + n * CELL_W
            frame.add(line(x, 1.19, x, -2.05, RULE, 1.4))
        for n in range(4):
            y = 1.19 - n * CELL_H
            frame.add(line(-6.47, y, 1.70, y, RULE, 1.7))
        for i, y in enumerate(YS):
            frame.add(self.formula("read", i, y, 40, INK, x=-5.98))
            self.supply.append(text(self.problem["supply"][i], SUPPLY_X, y, 32, MINT, True))
            for j, x in enumerate(XS):
                self.prices[i, j] = text(self.problem["costs"][i][j], x - 0.39, y + PRICE_Y, 27, GOLD)
        for j, x in enumerate(XS):
            frame.add(self.formula("read", 3 + j, 1.61, 40, INK, x=x))
            self.demand.append(text(self.problem["demand"][j], x, DEMAND_Y, 32, MINT, True))
        self.add(self.heading, frame, *self.prices.values(), *self.supply, *self.demand)
        if completed:
            for s in self.steps:
                self.amounts[s.row, s.col] = amount_at(s.row, s.col, s.amount)
            self.add(*self.amounts.values())

    def set_title(self, title):
        heading = self.header(title)
        self.replace(self.heading, heading)
        self.heading = heading

    def panel(self, *items):
        """每个元素可单独入场，切到下一步时一起退场。"""
        previous = self.right
        self.right = VGroup(*items)
        return [leave(previous)] if len(previous) else []

    def show_balance(self, cue, *extras):
        supply = self.formula(cue, 0, 0.56, 42, MINT)
        demand = self.formula(cue, 1, -0.70, 42, MINT)
        a = text("总产量", PANEL, 1.18, 24, MUTED)
        b = text("总需求", PANEL, -0.08, 24, MUTED)
        balanced = text("产销平衡", PANEL, -1.89, 34, GOLD, True)
        self.narrate(
            cue, *self.panel(a, b, supply, demand, balanced), *extras,
            appear(a), appear(supply, 0.16, 0.35), appear(b, 0.32, 0.51), appear(demand, 0.42, 0.64),
            pulse(VGroup(*self.supply), 0, 0.40), pulse(VGroup(*self.demand), 0.33, 0.69),
            appear(balanced, 0.69, 0.95),
        )

    def retire(self, step, start, end):
        """划线穿过单价，保留已圈出的运量。"""
        i, j = step.row, step.col
        cuts = VGroup()
        finished = set()
        if step.supply == step.amount:
            cuts.add(line(-5.39, YS[i] + PRICE_Y, 0.42, YS[i] + PRICE_Y, "#B98B86", 2.1))
            finished.update((i, k) for k in range(4))
        if step.demand == step.amount:
            x = XS[j] - 0.39
            cuts.add(line(x, 1.15, x, -2.01, "#B98B86", 2.1))
            finished.update((k, j) for k in range(3))
        darken = VGroup(*[self.prices[key] for key in sorted(finished - self.expired)])
        self.expired.update(finished)
        cuts.set_z_index(Z.OVERLAY + 1)
        return [draw(cuts, start, end), darken.animate(rate_func=timing(start, end)).set_color(DIM)]

    def allocate(self, cue, step, *, defer_cut=False, pause=0.24):
        i, j, price, supply, demand = step
        q = step.amount
        if self.cues[cue]["formulas"][1] != f"x_{{{i+1}{j+1}}}={q}":
            raise ValueError(f"{cue} 与最低运价分配结果不符")
        cell = focus(i, j)
        quantity = amount_at(i, j, q)
        self.amounts[i, j] = quantity
        route = math(rf"A_{i+1}\longrightarrow B_{j+1}", PANEL - 0.82, 1.39, 39)
        cost = text(f"单价 {price}", PANEL + 1.32, 1.39, 25, GOLD, True)
        chosen = self.formula(cue, 0, 0.48, 43)
        result = self.formula(cue, 1, -0.30, 49, BLUE)
        supply_note = text("余产", PANEL - 1.42, -1.16, 23, MINT)
        demand_note = text("余需", PANEL - 1.42, -1.82, 23, MINT)
        after_row = self.formula(cue, 2, -1.16, 36, MINT, x=PANEL + 0.52)
        after_col = self.formula(cue, -1, -1.82, 36, MINT, x=PANEL + 0.52)
        last = step == self.steps[-1]
        if last:
            outcome = "供需全部满足"
        elif supply == demand:
            outcome = "行列同时归零"
        elif supply < demand:
            outcome = f"划去第 {i+1} 行"
        else:
            outcome = f"划去第 {j+1} 列"
        action = text(outcome, PANEL, -2.52, 24, MINT if last else CORAL, True)
        old_s, old_d = self.supply[i], self.demand[j]
        new_s = text(supply - q, SUPPLY_X, YS[i], 32, MINT if supply > q else MUTED, True)
        new_d = text(demand - q, XS[j], DEMAND_Y, 32, MINT if demand > q else MUTED, True)
        self.supply[i], self.demand[j] = new_s, new_d
        notes = [cell, route, cost, chosen, result, supply_note, demand_note, after_row, after_col]
        closing = []
        if not defer_cut:
            notes.append(action)
            closing = [*self.retire(step, 0.77, 0.99), appear(action, 0.77, 0.98)]
        self.narrate(
            cue, *self.panel(*notes), appear(cell, 0.05, 0.19),
            appear(route, 0.10, 0.26), appear(cost, 0.15, 0.32), appear(chosen, 0.29, 0.50),
            appear(quantity, 0.40, 0.60), appear(result, 0.41, 0.61),
            appear(VGroup(supply_note, after_row), 0.51, 0.71), appear(VGroup(demand_note, after_col), 0.60, 0.80),
            ReplacementTransform(old_s, new_s, rate_func=timing(0.51, 0.71)),
            ReplacementTransform(old_d, new_d, rate_func=timing(0.60, 0.80)),
            *closing, pause=pause,
        )

    def row_costs(self, cue):
        heading = text("单价 × 运量", PANEL, 1.61, 26, GOLD, True)
        sums = [self.formula(cue, i, y, 37, INK) for i, y in enumerate(YS)]
        highlights = []
        for i, y in enumerate(YS):
            cells = VGroup(*[focus(r, c, BLUE) for r, c in self.amounts if r == i])
            start = 0.12 + 0.25 * i
            highlights.append(FadeIn(cells, rate_func=squish_rate_func(there_and_back, start, start + 0.35), remover=True))
        self.narrate(
            cue, *self.panel(heading, *sums), appear(heading),
            *[appear(item, 0.15 + 0.25 * i, 0.39 + 0.25 * i) for i, item in enumerate(sums)],
            *highlights,
        )

    def total(self, cue, caption, *, final_heading=None):
        total = self.formula(cue, 0, DEMAND_Y, 41, GOLD)
        title = text(caption, PANEL, 1.61, 26, GOLD, True)
        divider = line(2.15, -2.05, 6.52, -2.05)
        conversion = []
        if final_heading:
            new_header = self.header(final_heading)
            conversion = [leave(self.heading, start=0.62, end=0.73), appear(new_header, 0.73, 0.95)]
            self.heading = new_header
        self.narrate(
            cue, leave(self.right[0]), appear(title, 0.15, 0.35),
            *[pulse(row, 0.14 + k * 0.12, 0.37 + k * 0.12, BLUE) for k, row in enumerate(self.right[1:])],
            draw(divider, 0.21, 0.46), appear(total, 0.38, 0.66), *conversion, pause=1.45,
        )
        self.right = VGroup(title, *self.right[1:], divider, total)


class FillTable(TableScene):
    def construct(self):
        self.open_table("lesson", "最小元素法")
        rows = VGroup(*[band(-2.38, y, 8.14, 0.98, MINT) for y in YS])
        cols = VGroup(*[band(x, -0.43, 1.35, 4.83, BLUE) for x in XS])
        by_row = text("横着读，找产地", PANEL, 1.11, 28, MINT, True)
        by_col = text("竖着读，找销地", PANEL, -0.38, 28, BLUE, True)
        first = text("右边看还能发多少", PANEL, 0.48, 23, MUTED)
        second = text("下边看还需要多少", PANEL, -1.01, 23, MUTED)
        price = text("金色数字表示单位运价", PANEL, -2.01, 23, GOLD)
        self.narrate(
            "read", *self.panel(by_row, by_col, first, second, price), appear(by_row, 0, 0.22),
            appear(first, 0.20, 0.39), appear(by_col, 0.44, 0.64), appear(second, 0.61, 0.82),
            *[FadeIn(item, rate_func=squish_rate_func(there_and_back, i * 0.09, 0.33 + i * 0.09),
                     remover=True) for i, item in enumerate(rows)],
            *[appear(item, 0.48 + i * 0.09, 0.61 + i * 0.09) for i, item in enumerate(cols)],
            appear(price, 0.80, 0.98),
        )
        self.show_balance("balance", leave(cols))
        first, other = focus(0, 2), focus(2, 1)
        a = text("最低单位运价", PANEL, 1.04, 29, MUTED)
        b = self.formula("tie", 0, 0.14, 49, GOLD)
        c = text("并列时任选一格", PANEL, -1.20, 28, INK, True)
        self.narrate(
            "tie", *self.panel(a, b, c), appear(a), appear(first, 0.21, 0.40), appear(other, 0.32, 0.52),
            appear(b, 0.42, 0.67), appear(c, 0.71, 0.92),
        )
        route = self.formula("pick", 0, 1.06, 47)
        cost = self.formula("pick", 1, 0.02, 51, GOLD)
        question = text("这次该运几吨？", PANEL, -1.32, 29, BLUE, True)
        self.narrate(
            "pick", *self.panel(route, cost, question, first), leave(other), appear(route),
            pulse(self.prices[0, 2], 0.17, 0.63), appear(cost, 0.34, 0.60),
            pulse(self.supply[0], 0.55, 0.85), pulse(self.demand[2], 0.65, 0.95),
            appear(question, 0.70, 0.94),
        )
        self.allocate("fill13", self.steps[0], defer_cut=True)
        done = text("第三列已满足", PANEL, 1.09, 29, CORAL, True)
        demand = self.formula("cut3", 0, 0.26, 50, CORAL)
        remain = text("第一行可继续供货", PANEL, -0.82, 27, MINT)
        supply = self.formula("cut3", 1, -1.61, 48, MINT)
        self.narrate(
            "cut3", *self.panel(done, demand, remain, supply), appear(done), appear(demand, 0.21, 0.44),
            *self.retire(self.steps[0], 0.29, 0.65), appear(remain, 0.62, 0.82), appear(supply, 0.73, 0.94),
            pulse(self.supply[0], 0.64, 1),
        )
        self.allocate("fill32", self.steps[1], defer_cut=True)
        self.set_title("一行一列同时用完")
        exhausted = self.formula("exhausted", 0, 0.84, 51, CORAL)
        both = text("第三行、第二列退出", PANEL, -0.16, 26, INK)
        remember = text("记得检查基格数", PANEL, -1.51, 29, GOLD, True)
        self.narrate(
            "exhausted", *self.panel(exhausted, both, remember), appear(exhausted),
            *self.retire(self.steps[1], 0.13, 0.57), appear(both, 0.35, 0.58),
            appear(remember, 0.66, 0.94), pause=1.2,
        )
        self.set_title("在剩余格里找最低单价")
        options = VGroup(*[focus(i, j, MINT) for i in (0, 1) for j in (0, 3)])
        chosen = focus(1, 3)
        title = text("可选路线还剩 4 条", PANEL, 1.02, 28, MINT)
        cost = self.formula("pick24", 0, -0.06, 42, GOLD)
        cue = text("选第二行第四列", PANEL, -1.31, 27, INK)
        self.narrate(
            "pick24", *self.panel(title, cost, cue, chosen),
            FadeIn(options, rate_func=squish_rate_func(there_and_back, 0, 0.71), remover=True),
            appear(title), appear(cost, 0.36, 0.59), appear(chosen, 0.57, 0.79), appear(cue, 0.74, 0.97),
        )
        self.allocate("fill24", self.steps[2])
        self.allocate("fill14", self.steps[3])
        self.allocate("fill11", self.steps[4], pause=1.25)


class ZeroBasic(TableScene):
    def construct(self):
        self.open_table("lesson", "为什么要补一个零？", completed=True)
        title = text("实际发货的路线", PANEL, 1.01, 26, MUTED)
        count = text("5 格", PANEL, 0.04, 45, BLUE, True)
        prompt = text("还缺一个基格吗？", PANEL, -1.34, 27, GOLD)
        self.narrate(
            "count", *self.panel(title, count, prompt), appear(title), appear(count, 0.32, 0.61),
            *[pulse(digit, i * 0.10, i * 0.10 + 0.25) for i, digit in enumerate(self.amounts.values())],
            appear(prompt, 0.70, 0.96),
        )
        need = text("基格数", PANEL, 1.27, 27, MUTED)
        formula = self.formula("missing", 0, 0.51, 45)
        number = self.formula("missing", 1, -0.26, 45, BLUE)
        difference = self.formula("missing", 2, -1.56, 46, GOLD)
        self.narrate(
            "missing", *self.panel(need, formula, number, difference), appear(need), appear(formula, 0.18, 0.36),
            appear(number, 0.32, 0.56), pulse(self.amounts[2, 1], 0.44, 0.82),
            appear(difference, 0.74, 0.97),
        )
        self.draw_network()
        self.set_title("初始方案的运费")
        self.row_costs("subtotal")
        self.total("cost", "初始运费")
        self.compare_routes()

    def draw_network(self):
        # 按实际连通关系排布七个点，让五条实线与补零的虚线都清晰可见。
        nodes = VGroup()
        a = [zb(2.92, -0.19), zb(2.92, 1.11), zb(2.92, -1.56)]
        b = [zb(5.83, -0.68), zb(5.83, -1.72), zb(5.83, 0.25), zb(5.83, 1.18)]
        for pts, offset, isolated in ((a, 0, 2), (b, 3, 1)):
            for k, point in enumerate(pts):
                color = GOLD if k == isolated else BLUE
                ring = Circle(radius=0.343, stroke_width=2.7, color=color, fill_color=BG, fill_opacity=1)
                ring.move_to(point).set_z_index(Z.CARD_BG)
                name = self.formula("read", offset + k, point[1], 33, color, x=point[0])
                nodes.add(VGroup(ring, name))
        edges = VGroup(*[Line(a[i], b[j], color=GOLD if i == 2 else BLUE, stroke_width=3.1)
                         for i, j in self.amounts])
        caption = text("5 条路线，分成两组", PANEL, -2.54, 23, MUTED)
        mark = focus(2, 1)
        self.narrate(
            "groups", *self.panel(caption, mark), appear(nodes, 0.08, 0.25),
            draw(edges, 0.20, 0.69), appear(mark, 0.53, 0.77), appear(caption, 0.70, 0.96),
        )
        zero_i, zero_j = self.problem["zero_basic"]
        i, j = zero_i - 1, zero_j - 1
        bridge = DashedLine(a[i], b[j], color=GOLD, stroke_width=3.5, dash_length=0.115)
        candidate = focus(i, j)
        tag = text("连通两组，不成环", PANEL, -2.54, 24, GOLD)
        self.narrate(
            "link", *self.panel(tag), appear(candidate, 0.14, 0.40),
            draw(bridge, 0.27, 0.78), appear(tag, 0.67, 0.94),
        )
        zero = amount_at(i, j, 0)
        self.amounts[i, j] = zero
        eq = self.formula("zero", 0, -2.51, 40, GOLD)
        self.narrate(
            "zero", *self.panel(eq, nodes, edges, bridge, candidate),
            appear(zero, 0.20, 0.47), appear(eq, 0.37, 0.59),
            pulse(bridge, 0.60, 0.95, GOLD), pause=1.35,
        )

    def compare_routes(self):
        self.set_title("每次选最低单价，结果就最优吗？")
        old = [self.amounts[0, 0], self.amounts[2, 1]]
        old_cells = VGroup(focus(0, 0, CORAL), focus(2, 1, CORAL))
        before = text("原路线各取 2 吨", PANEL, 1.28, 26, CORAL, True)
        price = self.formula("exchange", 0, 0.59, 41, CORAL)
        question = text("两地各改送 2 吨呢？", PANEL, -1.07, 25, INK)
        self.narrate(
            "improve", *self.panel(question), appear(before), appear(old_cells, 0.14, 0.40),
            pulse(old[0], 0.22, 0.50), pulse(old[1], 0.36, 0.64),
            appear(price, 0.44, 0.70), appear(question, 0.71, 0.98),
        )
        swapped = VGroup(focus(0, 1, MINT), focus(2, 0, MINT))
        movements = VGroup()
        for i, j, k in ((0, 0, 1), (2, 1, 0)):
            movements.add(Arrow(
                zb(XS[j] + 0.145, YS[i] - 0.075), zb(XS[k] + 0.145, YS[i] - 0.075),
                color=MINT, buff=0.37, stroke_width=3.5, tip_length=0.15,
            ))
        after = text("换路线后各运 2 吨", PANEL, -0.20, 26, MINT, True)
        cheaper = self.formula("exchange", 1, -0.90, 41, MINT)
        total = self.formula("exchange", 2, -2.06, 49, GOLD)
        self.narrate(
            "exchange", leave(question), draw(movements, 0.07, 0.30),
            leave(old_cells, old[0], old[1], self.amounts[2, 0], start=0.18, end=0.36),
            appear(swapped, 0.21, 0.49), appear(amount_at(2, 1, 1), 0.34, 0.49),
            appear(amount_at(0, 1, 2), 0.33, 0.50), appear(amount_at(2, 0, 2), 0.35, 0.53),
            appear(after, 0.30, 0.50), appear(cheaper, 0.47, 0.68),
            appear(total, 0.70, 0.95), pause=1.35,
        )


class ExamPractice(TableScene):
    def construct(self):
        self.open_table("exam", "往年题 · 求初始方案")
        self.show_balance("practice")
        ask = text("先走哪两条路线？", PANEL, 0.94, 28, INK, True)
        tip = text("从最低单位运价开始", PANEL, 0.04, 25, GOLD)
        formula = self.formula("pause", 0, -1.17, 43, BLUE)
        self.narrate(
            "pause", *self.panel(ask, tip, formula), appear(ask),
            appear(tip, 0.30, 0.54), appear(formula, 0.57, 0.86), pause=1.8,
        )
        for cue, step in zip(("exam21", "exam23", "exam13", "exam32", "exam34", "exam14"), self.steps, strict=True):
            self.allocate(cue, step, pause=1.2 if cue == "exam14" else 0.24)

        self.clear()
        self.open_table("exam", "往年题 · 核算初始运费", completed=True)
        self.row_costs("exam_rows")
        self.total("exam_cost", "初始运费（百元）", final_heading="往年题 · 初始运费 8600 元")
        title = text("选格看最低单价", PANEL, 1.21, 27, GOLD, True)
        quantity = text("填量看剩余供需", PANEL, 0.44, 27, BLUE, True)
        formula = self.formula("recap", 0, -0.20, 39, BLUE)
        basis = text("核对基格数", PANEL, -1.06, 27, MINT, True)
        number = self.formula("recap", 1, -1.72, 40, MINT)
        self.set_title("最小元素法 · 初始运费 8600 元")
        self.narrate(
            "recap", leave(self.right), appear(title), appear(quantity, 0.31, 0.49),
            appear(formula, 0.41, 0.63), appear(basis, 0.63, 0.81), appear(number, 0.74, 0.95),
            *[pulse(obj, 0.60 + i * 0.043, 0.77 + i * 0.043) for i, obj in enumerate(self.amounts.values())],
            pause=1.8,
        )
