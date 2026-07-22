#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
八字命理计算引擎
=================
基于 sxtwl (寿星天文历) 进行精准排盘。
覆盖公历/农历转换、节气计算、干支排盘、十神、格局、旺衰、调候、神煞、大运。

用法:
    python bazi_calc.py --year 1990 --month 6 --day 15 --hour 12 --minute 0 --gender 男 --city 北京
    python bazi_calc.py --year 1990 --month 5 --day 23 --hour 8 --gender 女 --lunar
"""

import sys
import os
import json
import argparse

# 确保能找到 references 模块
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
SKILL_DIR = os.path.dirname(SCRIPT_DIR)
sys.path.insert(0, SKILL_DIR)
sys.path.insert(0, os.path.join(SKILL_DIR, 'references'))

from lookup_tables import (
    TIAN_GAN, DI_ZHI,
    GAN_WUXING, GAN_YINYANG,
    ZHI_WUXING, ZHI_CANGGAN, ZHI_SHENGXIAO, ZHI_SHICHEN,
    NAYIN_TABLE, NAYIN_WUXING_MAP,
    WUXING_SHENG, WUXING_KE, WUXING_BEI_SHENG, WUXING_BEI_KE,
    get_shishen, determine_geju, judge_wangshuai,
    TIAOHOU_YONGSHEN, TIAOHOU_COMMENTS,
    TIANYI_GUIREN, WENCHANG_GUIREN, TAOHUA_MAP,
    YIMA_MAP, HUAGAI_MAP, JIANGXING_MAP, XUETANG_MAP,
    LIUNIAN, WUXING_CAREER, CAREER_REFERENCE,
    GAN_HE, ZHI_LIU_HE, ZHI_SAN_HE,
    ZHI_CHONG_PAIRS, ZHI_XING,
)


def ensure_sxtwl():
    """确保 sxtwl 已安装"""
    try:
        import sxtwl
        return sxtwl
    except ImportError:
        print("正在安装 sxtwl (寿星天文历)...", file=sys.stderr)
        import subprocess
        subprocess.check_call([sys.executable, '-m', 'pip', 'install', 'sxtwl', '-q'])
        import sxtwl
        return sxtwl


def solar_to_ganzhi(sxtwl, year, month, day, hour, minute=0):
    """
    公历日期 → 八字四柱

    参数:
        sxtwl: sxtwl 模块
        year, month, day: 公历年月日
        hour: 小时 (0-23)
        minute: 分钟 (0-59)

    返回:
        dict: 八字四柱及元信息
    """
    day_obj = sxtwl.fromSolar(year, month, day)

    # 年柱 (立春换年，sxtwl 默认)
    ygz = day_obj.getYearGZ(False)

    # 月柱
    mgz = day_obj.getMonthGZ()

    # 日柱与时柱 —— 23点以后算次日
    if hour >= 23:
        # 晚子时，日柱用次日
        next_day = day_obj.after(1)
        dgz = next_day.getDayGZ()
        hgz = next_day.getHourGZ(hour)
    else:
        dgz = day_obj.getDayGZ()
        hgz = day_obj.getHourGZ(hour)

    # 转换为干支文字
    bazi = {
        'year':   {'gan': TIAN_GAN[ygz.tg], 'zhi': DI_ZHI[ygz.dz]},
        'month':  {'gan': TIAN_GAN[mgz.tg], 'zhi': DI_ZHI[mgz.dz]},
        'day':    {'gan': TIAN_GAN[dgz.tg], 'zhi': DI_ZHI[dgz.dz]},
        'hour':   {'gan': TIAN_GAN[hgz.tg], 'zhi': DI_ZHI[hgz.dz]},
    }

    # 农历信息
    lunar_year = day_obj.getLunarYear()
    lunar_month = day_obj.getLunarMonth()
    lunar_day = day_obj.getLunarDay()

    # 节气
    jieqi = None
    if day_obj.hasJieQi():
        jq_idx = day_obj.getJieQi()
        jieqi_names = [
            '冬至', '小寒', '大寒', '立春', '雨水', '惊蛰',
            '春分', '清明', '谷雨', '立夏', '小满', '芒种',
            '夏至', '小暑', '大暑', '立秋', '处暑', '白露',
            '秋分', '寒露', '霜降', '立冬', '小雪', '大雪',
        ]
        jieqi = jieqi_names[jq_idx] if 0 <= jq_idx < 24 else str(jq_idx)

    return {
        'bazi': bazi,
        'solar_date': f'{year}年{month}月{day}日',
        'lunar_date': f'{lunar_year}年{lunar_month}月{lunar_day}日',
        'hour': hour,
        'minute': minute,
        'jieqi': jieqi,
    }


def lunar_to_ganzhi(sxtwl, year, month, day, hour, minute=0, is_leap=False):
    """
    农历日期 → 八字四柱

    参数:
        sxtwl: sxtwl 模块
        year, month, day: 农历年月日
        hour, minute: 时间
        is_leap: 是否闰月
    """
    day_obj = sxtwl.fromLunar(year, month, day, is_leap)

    solar_year = day_obj.getSolarYear()
    solar_month = day_obj.getSolarMonth()
    solar_day = day_obj.getSolarDay()

    # 复用公历转换
    return solar_to_ganzhi(sxtwl, solar_year, solar_month, solar_day, hour, minute)


def build_analysis(bazi, gender, lunar_date, solar_date):
    """构建完整的八字分析数据"""

    year_gan, year_zhi = bazi['year']['gan'], bazi['year']['zhi']
    month_gan, month_zhi = bazi['month']['gan'], bazi['month']['zhi']
    day_gan, day_zhi = bazi['day']['gan'], bazi['day']['zhi']
    hour_gan, hour_zhi = bazi['hour']['gan'], bazi['hour']['zhi']

    ri_gan = day_gan  # 日主
    ri_zhi = day_zhi  # 夫妻宫

    # 所有天干列表（用于格局判定）
    all_gans = [year_gan, month_gan, day_gan, hour_gan]

    # ========== 十神计算 ==========
    pillars_detail = {}
    for pillar_name, (gan, zhi) in [
        ('year', (year_gan, year_zhi)),
        ('month', (month_gan, month_zhi)),
        ('day', (day_gan, day_zhi)),
        ('hour', (hour_gan, hour_zhi)),
    ]:
        ss_full, ss_short = get_shishen(ri_gan, gan)
        # 地支藏干十神
        cang_ss = []
        for cg in ZHI_CANGGAN[zhi]:
            css_full, css_short = get_shishen(ri_gan, cg)
            cang_ss.append({
                'gan': cg,
                'shishen': css_full,
                'shishen_short': css_short,
                'wuxing': GAN_WUXING[cg],
            })

        pillars_detail[pillar_name] = {
            'gan': gan,
            'zhi': zhi,
            'gan_wuxing': GAN_WUXING[gan],
            'zhi_wuxing': ZHI_WUXING[zhi],
            'gan_yinyang': GAN_YINYANG[gan],
            'shishen': ss_full,
            'shishen_short': ss_short,
            'cang_gan': cang_ss,
            'nayin': NAYIN_TABLE.get((gan, zhi), '未知'),
            'shengxiao': ZHI_SHENGXIAO[zhi],
        }

    # ========== 纳音 ==========
    nayins = {
        pillar: NAYIN_TABLE.get((bazi[pillar]['gan'], bazi[pillar]['zhi']), '未知')
        for pillar in ['year', 'month', 'day', 'hour']
    }

    # ========== 五行统计 ==========
    wuxing_count = {'木': 0, '火': 0, '土': 0, '金': 0, '水': 0}
    # 天干五行
    for p in ['year', 'month', 'day', 'hour']:
        wx = GAN_WUXING[bazi[p]['gan']]
        wuxing_count[wx] = wuxing_count.get(wx, 0) + 1
    # 地支本气五行
    for p in ['year', 'month', 'day', 'hour']:
        wx = ZHI_WUXING[bazi[p]['zhi']]
        wuxing_count[wx] = wuxing_count.get(wx, 0) + 1

    # ========== 格局判定 ==========
    geju_info = determine_geju(ri_gan, month_zhi, all_gans)

    # ========== 旺衰喜忌 ==========
    wangshuai_info = judge_wangshuai(ri_gan, bazi, month_zhi)

    # ========== 调候用神 ==========
    tiaohou = TIAOHOU_YONGSHEN.get(ri_gan, {}).get(month_zhi, None)
    tiaohou_info = {}
    if tiaohou:
        tiaohou_info = {
            'primary': tiaohou[0],
            'secondary': tiaohou[1],
            'description': tiaohou[2],
        }
        # 检查命局中是否已有调候用神（检查具体天干是否出现）
        has_primary = any(
            pillars_detail[p]['gan'] == tiaohou[0] or
            any(cg['gan'] == tiaohou[0] for cg in pillars_detail[p]['cang_gan'])
            for p in ['year', 'month', 'day', 'hour']
        )
        has_secondary = any(
            pillars_detail[p]['gan'] == tiaohou[1] or
            any(cg['gan'] == tiaohou[1] for cg in pillars_detail[p]['cang_gan'])
            for p in ['year', 'month', 'day', 'hour']
        )
        tiaohou_info['has_primary'] = has_primary
        tiaohou_info['has_secondary'] = has_secondary
        comment = TIAOHOU_COMMENTS.get(tiaohou[0], '')
        tiaohou_info['comment'] = comment

        # 判断调候等级
        if has_primary and has_secondary:
            tiaohou_info['level'] = '上等 — 调候用神俱全，气候得宜，格局层次高'
        elif has_primary:
            tiaohou_info['level'] = '中等 — 首选调候到位，次选不足，格局层次中等偏上'
        elif has_secondary:
            tiaohou_info['level'] = '中下等 — 次选用神有根，首选缺失，需大运补足'
        else:
            tiaohou_info['level'] = '下等 — 调候用神两失，命局寒暖燥湿失衡，需大运来补'

    # ========== 神煞 ==========
    shensha = []
    # 天乙贵人 (以日干和年干查)
    tianyi_zhi = TIANYI_GUIREN.get(ri_gan, [])
    for p in ['year', 'month', 'day', 'hour']:
        if bazi[p]['zhi'] in tianyi_zhi:
            shensha.append({
                'name': '天乙贵人',
                'pillar': p,
                'meaning': '命中带天乙贵人，主逢凶化吉，遇难有贵人相助，一生较少大灾大难。',
            })
            break

    # 文昌贵人 (以日干查)
    wenchang_zhi = WENCHANG_GUIREN.get(ri_gan, '')
    for p in ['year', 'month', 'day', 'hour']:
        if bazi[p]['zhi'] == wenchang_zhi:
            shensha.append({
                'name': '文昌贵人',
                'pillar': p,
                'meaning': '文昌入命，主聪明好学，文笔出众，利考试升学和学术研究。',
            })
            break

    # 桃花 (以日支查)
    taohua_zhi = TAOHUA_MAP.get(ri_zhi, '')
    for p in ['year', 'month', 'day', 'hour']:
        if bazi[p]['zhi'] == taohua_zhi:
            shensha.append({
                'name': '桃花',
                'pillar': p,
                'meaning': '命带桃花，主异性缘佳，人缘好。桃花在日时，主配偶相貌佳；桃花在年月，主早年人缘旺。',
            })
            break

    # 驿马 (以日支查)
    yima_zhi = YIMA_MAP.get(ri_zhi, '')
    for p in ['year', 'month', 'day', 'hour']:
        if bazi[p]['zhi'] == yima_zhi:
            shensha.append({
                'name': '驿马',
                'pillar': p,
                'meaning': '驿马入命，主好动不喜静，一生多奔波走动，利外地发展。逢冲则动象更明显。',
            })
            break

    # ========== 大运排法 ==========
    is_yang_nian = GAN_YINYANG[year_gan] == '阳'
    if gender == '男':
        forward = is_yang_nian
    else:
        forward = not is_yang_nian

    month_idx = DI_ZHI.index(month_zhi)
    dayun_list = []
    for i in range(8):
        if forward:
            next_idx = (month_idx + i + 1) % 12
        else:
            next_idx = (month_idx - i - 1) % 12
        next_zhi = DI_ZHI[next_idx]
        # 推大运天干 (月柱天干为起点)
        month_gan_idx = TIAN_GAN.index(month_gan)
        if forward:
            next_gan_idx = (month_gan_idx + i + 1) % 10
        else:
            next_gan_idx = (month_gan_idx - i - 1) % 10
        next_gan = TIAN_GAN[next_gan_idx]
        # 起运年龄 (约3天=1岁, 简化处理)
        dayun_list.append({
            'index': i + 1,
            'ganzhi': f'{next_gan}{next_zhi}',
            'gan': next_gan,
            'zhi': next_zhi,
            'approx_age': f'{(i+1)*10}岁',
            'wuxing_gan': GAN_WUXING[next_gan],
            'wuxing_zhi': ZHI_WUXING[next_zhi],
        })

    dayun_info = {
        'direction': '顺排' if forward else '逆排',
        'rule': f'{"阳" if is_yang_nian else "阴"}年{gender}命：{("阳男/阴女顺排" if forward else "阴男/阳女逆排")}',
        'steps': dayun_list,
    }

    # ========== 流年运势 (2026-2027) ==========
    liunian_info = {}
    for year, (gan, zhi, wx, nayin) in LIUNIAN.items():
        liunian_info[str(year)] = {
            'gan': gan,
            'zhi': zhi,
            'wuxing': wx,
            'nayin': nayin,
        }

    # ========== 地支关系 ==========
    zhi_relations = []
    # 六合
    for p1 in ['year', 'month', 'day', 'hour']:
        for p2 in ['year', 'month', 'day', 'hour']:
            if p1 < p2:
                z1, z2 = bazi[p1]['zhi'], bazi[p2]['zhi']
                if (z1, z2) in ZHI_LIU_HE:
                    zhi_relations.append({
                        'type': '六合',
                        'pillars': [p1, p2],
                        'detail': f'{z1}{z2}合化{ZHI_LIU_HE[(z1, z2)]}',
                    })
    # 六冲
    for p1, p2 in ZHI_CHONG_PAIRS:
        for bp1 in ['year', 'month', 'day', 'hour']:
            for bp2 in ['year', 'month', 'day', 'hour']:
                if bp1 < bp2 and bazi[bp1]['zhi'] == p1 and bazi[bp2]['zhi'] == p2:
                    zhi_relations.append({
                        'type': '六冲',
                        'pillars': [bp1, bp2],
                        'detail': f'{p1}{p2}相冲',
                    })

    # 三刑
    for p1 in ['year', 'month', 'day', 'hour']:
        for p2 in ['year', 'month', 'day', 'hour']:
            if p1 < p2:
                z1, z2 = bazi[p1]['zhi'], bazi[p2]['zhi']
                if z1 in ZHI_XING and ZHI_XING[z1] == z2:
                    zhi_relations.append({
                        'type': '相刑',
                        'pillars': [p1, p2],
                        'detail': f'{z1}{z2}相刑',
                    })

    # ========== 天干合 ==========
    gan_he_relations = []
    for p1 in ['year', 'month', 'day', 'hour']:
        for p2 in ['year', 'month', 'day', 'hour']:
            if p1 < p2:
                g1 = bazi[p1]['gan']
                if g1 in GAN_HE and GAN_HE[g1][0] == bazi[p2]['gan']:
                    gan_he_relations.append({
                        'pillars': [p1, p2],
                        'detail': f'{g1}{GAN_HE[g1][0]}合化{GAN_HE[g1][1]}',
                    })

    # ========== 职业建议 ==========
    career_suggestions = []
    xi_shen = wangshuai_info.get('xi_ji', {}).get('xi_shen', [])
    for wx in xi_shen:
        careers = WUXING_CAREER.get(wx, '')
        if careers:
            career_suggestions.append(f'{wx}属性行业：{careers}')
    # 加入十神职业建议
    for pillar in ['month', 'day', 'hour']:
        ss = pillars_detail[pillar]['shishen']
        if ss in CAREER_REFERENCE:
            career_suggestions.append(f'因{ss}旺盛，适合：{CAREER_REFERENCE[ss]}')

    return {
        'bazi': bazi,
        'gender': gender,
        'solar_date': solar_date,
        'lunar_date': lunar_date,
        'ri_gan': ri_gan,
        'ri_zhi': ri_zhi,
        'ri_wuxing': GAN_WUXING[ri_gan],
        'ri_yinyang': GAN_YINYANG[ri_gan],
        'pillars': pillars_detail,
        'wuxing_count': wuxing_count,
        'nayins': nayins,
        'geju': geju_info,
        'wangshuai': wangshuai_info,
        'tiaohou': tiaohou_info,
        'shensha': shensha,
        'dayun': dayun_info,
        'liunian': liunian_info,
        'zhi_relations': zhi_relations,
        'gan_he_relations': gan_he_relations,
        'career_suggestions': career_suggestions[:5],
    }


def format_output(data):
    """格式化输出为 JSON"""
    return json.dumps(data, ensure_ascii=False, indent=2)


def main():
    parser = argparse.ArgumentParser(description='八字命理排盘计算引擎')
    parser.add_argument('--year', type=int, required=True, help='出生年份')
    parser.add_argument('--month', type=int, required=True, help='出生月份')
    parser.add_argument('--day', type=int, required=True, help='出生日期')
    parser.add_argument('--hour', type=int, default=12, help='出生小时 (0-23)')
    parser.add_argument('--minute', type=int, default=0, help='出生分钟')
    parser.add_argument('--gender', type=str, default='男', choices=['男', '女'], help='性别')
    parser.add_argument('--lunar', action='store_true', help='日期为农历')
    parser.add_argument('--city', type=str, default='北京', help='出生城市 (备选)')
    parser.add_argument('--output', type=str, default=None, help='输出JSON文件路径 (默认输出到脚本目录下的 bazi_output.json)')
    parser.add_argument('--json', action='store_true', default=True, help='以JSON格式输出')

    args = parser.parse_args()

    # 确保stdout使用utf-8编码
    if hasattr(sys.stdout, 'reconfigure'):
        try:
            sys.stdout.reconfigure(encoding='utf-8')
        except Exception:
            pass

    sxtwl = ensure_sxtwl()

    if args.lunar:
        result = lunar_to_ganzhi(
            sxtwl, args.year, args.month, args.day,
            args.hour, args.minute
        )
    else:
        result = solar_to_ganzhi(
            sxtwl, args.year, args.month, args.day,
            args.hour, args.minute
        )

    # 构建完整分析
    bazi = result['bazi']
    analysis = build_analysis(
        bazi, args.gender,
        result['lunar_date'], result['solar_date']
    )

    # 合并基本信息
    output = {
        'input': {
            'year': args.year,
            'month': args.month,
            'day': args.day,
            'hour': args.hour,
            'minute': args.minute,
            'gender': args.gender,
            'is_lunar': args.lunar,
            'city': args.city,
        },
        'calendar': {
            'solar_date': result['solar_date'],
            'lunar_date': result['lunar_date'],
            'jieqi': result['jieqi'],
        },
        'analysis': analysis,
    }

    json_str = format_output(output)

    # 写入文件（确保 UTF-8 编码被正确保留）
    output_path = args.output
    if output_path is None:
        output_path = os.path.join(SCRIPT_DIR, 'bazi_output.json')

    with open(output_path, 'w', encoding='utf-8') as f:
        f.write(json_str)

    # 也输出到 stdout（模型可以通过 Read 工具读取文件来获取正确编码的数据）
    print(json_str)
    print(f'\n[结果已保存至: {output_path}]', file=sys.stderr)

    return 0


if __name__ == '__main__':
    sys.exit(main())
