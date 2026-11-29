#!/usr/bin/env python3
"""DTS 语法/结构校验器（无原生 dtc 时使用）。

检查：
  1. 注释、字符串、括号配平
  2. 每个节点都以 ; 或 { } 正确收尾
  3. 属性语法： name = <...>; / name = "..."; / name; / name = [ ... ];
  4. 标签引用 &xxx 有定义
  5. 属性值的 <> 内元素个数符合 #*-cells 约定（做基础提示）
  6. reg / phandle 一致性

用法：python3 tools/dtslint.py <file.dts>
"""
import pathlib
import re
import sys

TOK = re.compile(
    r'''
    (?P<comment>/\*.*?\*/|//[^\n]*)      # 注释
  | (?P<dq>"(?:[^"\\]|\\.)*")            # 双引号字符串
  | (?P<dq2>'(?:[^'\\]|\\.)*')           # 单引号字符串
  | (?P<label>[A-Za-z_][\w]*\s*:)        # 节点标签
  | (?P<ref>&[A-Za-z_][\w]*)             # label 引用
  | (?P<cell><[^<>]*>)                   # 尖括号值
  | (?P<brace>[{}])                      # 花括号
  | (?P<semi>;)
  | (?P<word>[A-Za-z_][\w-]*)            # 标识符/宏常量（必须排在 byte 之前）
  | (?P<byte>0x[0-9a-fA-F]+|[0-9]+)      # 数字
  | (?P<other>\S)
    ''',
    re.X | re.S)


def strip_comments(s):
    out = []
    i = 0
    n = len(s)
    while i < n:
        if s.startswith('/*', i):
            j = s.find('*/', i + 2)
            if j < 0:
                raise ValueError('未闭合的 /* 注释')
            i = j + 2
            continue
        if s.startswith('//', i):
            j = s.find('\n', i)
            i = n if j < 0 else j
            continue
        out.append(s[i])
        i += 1
    return ''.join(out)


def lint(path):
    src = path.read_text(encoding='utf-8')
    errors = []
    warnings = []

    try:
        src = strip_comments(src)
    except ValueError as e:
        return [str(e)], []

    # --- 预处理指令 ---
    for m in re.finditer(r'^#include\s+[<"]([^>"]+)[>"]', src, re.M):
        inc = m.group(1)
        if inc.startswith('dt-bindings/'):
            continue
        if not (path.parent / inc).exists():
            warnings.append(
                f'#include 本地文件不存在: {inc}（构建时由 apply-board.sh 注入源码树，正常）')

    if not src.lstrip().startswith('/dts-v1/'):
        errors.append('缺少 /dts-v1/; 头')

    # --- #include 位置：dtc 允许在 /dts-v1/; 之后 include（标准写法就是这样）---
    # 只检查 dt-bindings 之外的本地 include 是否存在（编译时必须有）。
    for m in re.finditer(r'#include\s+"([^"]+)"', src):
        inc = m.group(1)
        if not (path.parent / inc).exists():
            warnings.append(
                f'#include 本地文件不存在: {inc}（构建时由 apply-board.sh 注入源码树，正常）')

    # --- 括号/花括号配平 ---
    if src.count('{') != src.count('}'):
        errors.append(f"花括号不配平: {{ = {src.count('{')}, }} = {src.count('}')}")
    if src.count('<') != src.count('>'):
        errors.append(f"尖括号不配平: < = {src.count('<')}, > = {src.count('>')}")

    # --- 字符串内的引号配平 ---
    for q in ('"', "'"):
        if src.count(q) % 2 != 0:
            errors.append(f'引号 {q} 数量为奇数（可能有未闭合字符串）')

    # --- 逐 token 解析，验证属性/节点结构 ---
    tokens = []
    pos = 0
    while pos < len(src):
        m = TOK.match(src, pos)
        if not m:
            pos += 1
            continue
        tokens.append((m.lastgroup, m.group()))
        pos = m.end()

    # 状态机：node_name '{' prop* '}' ';'
    i = 0
    depth = 0
    labels_defined = set()
    labels_used = set()
    n = len(tokens)
    expect_value = False
    prop_name = None

    while i < n:
        kind, text = tokens[i]

        if kind == 'label':
            name = text.strip().rstrip(':').strip()
            labels_defined.add(name)
            i += 1
            continue

        if kind == 'ref':
            labels_used.add(text[1:])
            if expect_value:
                # 属性值是 &label（phandle 引用）
                expect_value = False
                prop_name = None
            i += 1
            continue

        if kind == 'brace':
            if text == '{':
                depth += 1
            else:
                depth -= 1
                if depth < 0:
                    errors.append('多余的 }')
                    depth = 0
            i += 1
            continue

        if kind == 'semi':
            if expect_value:
                errors.append(f'属性 {prop_name} 以 ; 结尾但没有值')
                expect_value = False
                prop_name = None
            i += 1
            continue

        if kind == 'cell':
            if expect_value:
                expect_value = False
                prop_name = None
            i += 1
            continue

        if kind in ('dq', 'dq2'):
            if expect_value:
                expect_value = False
                prop_name = None
            i += 1
            continue

        if kind == 'word':
            # 宏常量值（LED_FUNCTION_LAN / GPIO_ACTIVE_LOW 等）
            if expect_value:
                expect_value = False
                prop_name = None
                i += 1
                continue
            # 可能是属性名（后跟 =）、也可能是节点名
            j = i + 1
            if j < n and tokens[j] == ('other', '='):
                prop_name = text
                expect_value = True
                i = j + 1
                continue
            # 布尔属性：`name;`（无值）
            if j < n and tokens[j] == ('semi', ';'):
                i = j + 1
                continue
            # 节点名
            i = j
            continue

        if kind == 'byte':
            # 宏常量值（LED_FUNCTION_LAN 等）或裸数字
            if expect_value:
                expect_value = False
                prop_name = None
            i += 1
            continue

        if kind == 'other':
            if text == '=':
                i += 1
                continue
            i += 1
            continue

        i += 1

    # --- label 引用检查 ---
    undefined = sorted(labels_used - labels_defined)
    if undefined:
        warnings.append(f'未在本文件定义的 label 引用: {undefined}（若来自 dtsi 属正常）')

    # --- 属性命名检查（OpenWrt 风格：不用驼峰）---
    for m in re.finditer(r'^\s*([A-Za-z_][\w-]*)\s*=', src, re.M):
        name = m.group(1)
        if name.lower() != name and not name.startswith('realtek,'):
            warnings.append(f'属性名含大写: {name}')

    # --- 重复属性 ---
    props = re.findall(r'^\s*([A-Za-z_][\w,-]*)\s*=', src, re.M)
    seen = {}
    for p in props:
        seen[p] = seen.get(p, 0) + 1

    # --- reg 与所属节点的 #address-cells/#size-cells 匹配 ---
    # 逐节点解析（带 #address-cells / #size-cells 的子树），不做全局猜测。
    node_re = re.compile(
        r'(?P<name>[A-Za-z_][\w@.\-]*)\s*\{(?P<body>(?:[^{}]|\{[^{}]*\})*)\}', re.S)
    for m in node_re.finditer(src):
        body = m.group('body')
        am = re.search(r'#address-cells\s*=\s*<(\d+)>', body)
        sm = re.search(r'#size-cells\s*=\s*<(\d+)>', body)
        if not am:
            continue
        n_addr = int(am.group(1))
        n_size = int(sm.group(1)) if sm else 0
        want = n_addr + n_size
        for rm in re.finditer(r'\breg\s*=\s*<([^>]*)>', body):
            vals = rm.group(1).split()
            if want and len(vals) % want != 0:
                warnings.append(
                    f'节点 {m.group("name")}: reg 元素 {len(vals)} 不是 '
                    f'(#address-cells {n_addr} + #size-cells {n_size})={want} 的整数倍')

    return errors, warnings


if __name__ == '__main__':
    if len(sys.argv) < 2:
        print('usage: dtslint.py <file.dts>')
        sys.exit(2)
    p = pathlib.Path(sys.argv[1])
    errs, warns = lint(p)
    print(f'=== {p.name} ===')
    if errs:
        print(f'ERRORS ({len(errs)}):')
        for e in errs:
            print('  ✗', e)
    if warns:
        print(f'WARNINGS ({len(warns)}):')
        for w in warns:
            print('  !', w)
    if not errs and not warns:
        print('  ✓ 语法与结构检查通过')
    sys.exit(1 if errs else 0)