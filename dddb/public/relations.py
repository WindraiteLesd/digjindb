"""人际关系条目的编码 / 解码(用户 m22489).

以前一条人际关系只是一个名字(``"illi"``); 用户 m22489 要求「可以输入文字
用于在前方显示与该艺人的关系」, 所以一条记录变成「可选的前置标签 + 名字」:

    {"label": "友人", "name": "illi"}

为什么不把两者拼成一个字符串存进 payload? 因为艺人名里**真的有冒号**
(线上库实测 1049 个名字里有 7 个含 ``:``, 比如 ``Composer:No.IX``),
一拼接就得猜哪个冒号是分隔符 —— 猜错就把名字切成两半。所以:

* payload 里存**结构化**的 dict, 不做字符串拼接;
* 只有**表单隐藏域**(HTML 只能是字符串)用 ``\\t``(制表符)分隔 ——
  名字里不可能出现制表符, 用户也不该手打;
* 读取时三种形状都吃: dict / ``"标签\\t名字"`` / 纯名字(老数据)。

全角冒号 ``：`` 额外当一次宽松分隔符: 万一用户直接在名字框里敲
``友人：illi``, 也当成标签 + 名字处理。线上 1049 个名字里**没有**任何一个
含 ``：``, 而半角 ``:`` 有 7 个, 所以只认全角那一个, 不会误伤。
"""

from __future__ import annotations

from typing import Any, Iterable, Mapping, Sequence

# 表单隐藏域里的「标签 | 名字」分隔符。制表符不会出现在艺人名里。
SEP = "\t"

# 宽松分隔符: 用户在名字输入框里顺手敲的全角冒号。
LOOSE_SEP = "："

# 标签最长几个字。它要在 chip 里显示, 太长会把行撑爆。
MAX_LABEL = 24


def clean_label(value: Any) -> str:
    """规整前置标签: 去掉首尾空白与控制字符, 超长截断。"""
    text = " ".join(str(value or "").split())
    return text[:MAX_LABEL]


def clean_name(value: Any) -> str:
    """规整艺人名: 合并内部空白(换行会让列表错位), 去掉首尾空白。"""
    return " ".join(str(value or "").split())


def parts_of(item: Any) -> tuple[str, str]:
    """把一条关系记录拆成 ``(标签, 名字)``.

    吃的形状:
      * ``{"label": "友人", "name": "illi"}`` —— 现在写进 payload 的形状
      * ``"友人\\tilli"`` —— 隐藏域 / 老一点的字符串写法
      * ``"友人：illi"`` —— 用户在名字框里手敲的全角冒号
      * ``"illi"`` —— m22070 之前只有名字的老数据
    """
    if isinstance(item, Mapping):
        return clean_label(item.get("label")), clean_name(item.get("name"))
    text = str(item or "").strip()
    if not text:
        return "", ""
    if SEP in text:
        label, _, name = text.partition(SEP)
        return clean_label(label), clean_name(name)
    if LOOSE_SEP in text:
        label, _, name = text.partition(LOOSE_SEP)
        # 冒号后面空着就当它是名字的一部分(比如名字本身以「：」结尾)
        if clean_name(name):
            return clean_label(label), clean_name(name)
    return "", clean_name(text)


def decode_payload(raw: Any) -> list[dict[str, str]]:
    """payload 里的 ``relations`` -> 规整的记录列表(去掉空名字、去重)。"""
    if isinstance(raw, str):
        return decode_form(raw)
    if not isinstance(raw, (list, tuple)):
        return []
    out: list[dict[str, str]] = []
    seen: set[str] = set()
    for item in raw:
        label, name = parts_of(item)
        if not name or name.lower() in seen:
            continue
        seen.add(name.lower())
        out.append({"label": label, "name": name})
    return out


def decode_form(text: Any) -> list[dict[str, str]]:
    """表单隐藏域(换行分条, 每条形如 ``标签\\t名字``) -> 记录列表。"""
    return decode_payload([line for line in str(text or "").splitlines() if line.strip()])


def names_of(rows: Iterable[Any]) -> list[str]:
    """记录列表 -> 纯名字列表(候选池剔除已选、同专辑共同署名比对用)。"""
    out: list[str] = []
    for item in rows:
        _, name = parts_of(item)
        if name and name.lower() not in {one.lower() for one in out}:
            out.append(name)
    return out


def encode(rows: Iterable[Any]) -> str:
    """记录列表 -> 隐藏域的值(换行分条; 有标签的用 ``\\t`` 拼)。

    与 :meth:`PublicSite._split_names` 的换行语义一致 —— 名字里可能有「、」,
    只有换行是不会出现在名字里的分隔符。
    """
    lines: list[str] = []
    for item in rows:
        label, name = parts_of(item)
        if not name:
            continue
        lines.append((label + SEP + name) if label else name)
    return "\n".join(lines)


def to_payload(rows: Iterable[Any]) -> list[dict[str, str]]:
    """写库前的规整(只留 label/name 两个键, 别把表单杂项带进 payload)."""
    return [{"label": label, "name": name}
            for label, name in (parts_of(one) for one in rows) if name]
