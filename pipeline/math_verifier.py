"""SymPy 数学真值校验器 + LaTeX 常见笔误静态审计器。"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Dict, List

import sympy as sp


def _build_namespace(symbols_list: List[str]) -> Dict[str, Any]:
    ns: Dict[str, Any] = {
        "I": sp.I,
        "pi": sp.pi,
        "E": sp.E,
        "oo": sp.oo,
        "exp": sp.exp,
        "sin": sp.sin,
        "cos": sp.cos,
        "tan": sp.tan,
        "log": sp.log,
        "sqrt": sp.sqrt,
        "factorial": sp.factorial,
        "diff": sp.diff,
        "integrate": sp.integrate,
        "limit": sp.limit,
        "residue": sp.residue,
        "simplify": sp.simplify,
        "Integer": sp.Integer,
        "Rational": sp.Rational,
    }
    for name in symbols_list:
        ns[name] = sp.Symbol(name)
    return ns


def _eval_expr(expr_str: str, ns: Dict[str, Any]) -> sp.Expr:
    return sp.sympify(expr_str, locals=ns)


def run_symbolic_check(check: Dict[str, Any]) -> Dict[str, Any]:
    """执行单条 SymPy 符号真值验算。"""
    cid = check.get("id", "unnamed")
    kind = check.get("kind", "equality")
    desc = check.get("description", "")
    syms = check.get("symbols", ["z", "x", "y", "a", "r", "theta", "n"])
    ns = _build_namespace(syms)

    try:
        if kind == "equality":
            lhs = _eval_expr(check["lhs"], ns)
            rhs = _eval_expr(check["rhs"], ns)
            diff_val = sp.simplify(lhs - rhs)
            passed = diff_val == 0
            detail = f"simplify(lhs - rhs) = {diff_val}"

        elif kind == "cauchy_riemann":
            # 校验解析函数 f(z) = u(x,y) + i*v(x,y) 是否满足 u_x = v_y 且 u_y = -v_x
            u = _eval_expr(check["u"], ns)
            v = _eval_expr(check["v"], ns)
            x, y = ns["x"], ns["y"]
            c1 = sp.simplify(sp.diff(u, x) - sp.diff(v, y))
            c2 = sp.simplify(sp.diff(u, y) + sp.diff(v, x))
            passed = (c1 == 0) and (c2 == 0)
            detail = f"u_x - v_y = {c1}, u_y + v_x = {c2}"

        elif kind == "residue":
            func = _eval_expr(check["expr"], ns)
            var = ns[check.get("var", "z")]
            pole = _eval_expr(str(check["pole"]), ns)
            expected = _eval_expr(str(check["expected"]), ns)
            computed = sp.simplify(sp.residue(func, var, pole))
            passed = sp.simplify(computed - expected) == 0
            detail = f"computed={computed}, expected={expected}"

        elif kind == "limit":
            func = _eval_expr(check["expr"], ns)
            var = ns[check.get("var", "z")]
            point = _eval_expr(str(check["point"]), ns)
            expected = _eval_expr(str(check["expected"]), ns)
            computed = sp.simplify(sp.limit(func, var, point))
            passed = sp.simplify(computed - expected) == 0
            detail = f"computed={computed}, expected={expected}"

        elif kind == "contour_power_integral":
            # 验证 ∮ (z-a)^n dz 在极坐标 z-a = r*exp(i*theta) 下从 0 到 2*pi 的定积分
            n_val = int(check["n"])
            theta = sp.Symbol("theta", real=True)
            r = sp.Symbol("r", positive=True)
            integrand = (r * sp.exp(sp.I * theta)) ** n_val * (sp.I * r * sp.exp(sp.I * theta))
            computed = sp.simplify(sp.integrate(integrand, (theta, 0, 2 * sp.pi)))
            expected = _eval_expr(str(check["expected"]), ns)
            passed = sp.simplify(computed - expected) == 0
            detail = f"n={n_val}: computed={computed}, expected={expected}"

        else:
            return {
                "id": cid,
                "description": desc,
                "passed": False,
                "detail": f"未知验算类型: {kind}",
            }

        return {
            "id": cid,
            "description": desc,
            "passed": bool(passed),
            "detail": detail,
        }
    except Exception as exc:
        return {
            "id": cid,
            "description": desc,
            "passed": False,
            "detail": f"验算异常: {exc}",
        }


def audit_latex_formulas(spec: Dict[str, Any]) -> List[Dict[str, Any]]:
    """对分镜中的所有 LaTeX 公式做静态笔误审计（直击原片 d/dx F(z) 与下标错写痛点）。"""
    issues: List[Dict[str, Any]] = []
    primary_var = spec.get("math_conventions", {}).get("primary_var", "z")

    for scene in spec.get("scenes", []):
        for beat in scene.get("beats", []):
            beat_id = beat.get("id", "unknown")
            for idx, formula in enumerate(beat.get("formulas", [])):
                # 1. 大括号配对检查
                if formula.count("{") != formula.count("}"):
                    issues.append(
                        {
                            "severity": "error",
                            "beat_id": beat_id,
                            "formula_index": idx,
                            "formula": formula,
                            "message": "LaTeX 花括号 `{` 与 `}` 数量不匹配",
                        }
                    )

                # 2. \left 与 \right 配对检查
                if len(re.findall(r"\\left\b", formula)) != len(re.findall(r"\\right\b", formula)):
                    issues.append(
                        {
                            "severity": "error",
                            "beat_id": beat_id,
                            "formula_index": idx,
                            "formula": formula,
                            "message": "`\\left` 与 `\\right` 数量不匹配",
                        }
                    )

                # 3. 导数变量与目标函数自变量不一致检查（拦截原片 \frac{d}{dx}F(z) 类笔误）
                deriv_matches = re.findall(
                    r"\\frac\{\\?(?:mathrm\{)?d\}?\}\{\\?(?:mathrm\{)?d\}?\s*([a-zA-Z])\}\s*([A-Za-z]\([a-zA-Z]\))",
                    formula,
                )
                for d_var, target_call in deriv_matches:
                    inner_var = target_call[-2]
                    if d_var != inner_var:
                        issues.append(
                            {
                                "severity": "error",
                                "beat_id": beat_id,
                                "formula_index": idx,
                                "formula": formula,
                                "message": f"疑似导数自变量笔误：对 `{d_var}` 求导，但函数自变量是 `{inner_var}`（{target_call}）",
                            }
                        )

                # 4. 复积分微元与被积变量一致性提示
                if f"({primary_var})" in formula and re.search(r"\\oint|\\int", formula):
                    if re.search(r"(?:mathrm\{d\}|d)x\b", formula) and "dx-v" not in formula.replace(" ", ""):
                        issues.append(
                            {
                                "severity": "warning",
                                "beat_id": beat_id,
                                "formula_index": idx,
                                "formula": formula,
                                "message": f"公式含主变量 `{primary_var}` 但积分微元出现了 `dx`，请确认是否属于实部/虚部展开",
                            }
                        )

            # 5. 若显式声明了多极点预期变量校验，检查是否存在复制粘贴漏改
            for pole_rule in beat.get("pole_var_checks", []):
                formula_text = " ".join(beat.get("formulas", []))
                expected_token = pole_rule["must_contain"]
                if expected_token not in formula_text:
                    issues.append(
                        {
                            "severity": "error",
                            "beat_id": beat_id,
                            "formula_index": -1,
                            "formula": expected_token,
                            "message": f"极点代入一致性检查失败：缺少预期项 `{expected_token}`（疑似复制粘贴未改极点变量）",
                        }
                    )

    return issues


def verify_spec(spec: Dict[str, Any], report_path: Path) -> Dict[str, Any]:
    """运行完整数学真值与公式笔误审计，保存 JSON 报告。"""
    sym_results = [run_symbolic_check(item) for item in spec.get("math_checks", [])]
    latex_issues = audit_latex_formulas(spec)

    sym_failed = [r for r in sym_results if not r["passed"]]
    latex_errors = [i for i in latex_issues if i["severity"] == "error"]

    report = {
        "episode_id": spec.get("episode_id", "unknown"),
        "passed": (len(sym_failed) == 0) and (len(latex_errors) == 0),
        "symbolic_summary": {
            "total": len(sym_results),
            "passed": len(sym_results) - len(sym_failed),
            "failed": len(sym_failed),
        },
        "symbolic_checks": sym_results,
        "latex_audit_issues": latex_issues,
    }
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    return report
