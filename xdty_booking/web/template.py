from datetime import datetime, timedelta
from html import escape
from xdty_booking.config import SNIPE_DEFAULT_POLL_INTERVAL, SNIPE_POLL_INTERVAL_OPTIONS
from xdty_booking.security.auth import get_auth_status

MAX_PRIORITY_SLOTS = 3

def _slot_at(value, index: int) -> str:
    """取某天第 index 优先级的时段；旧配置里的单个字符串按一个时段处理"""
    slots = value if isinstance(value, list) else ([value] if value else [])
    return slots[index] if index < len(slots) else ""

def _html(value) -> str:
    return escape(str(value if value is not None else ""), quote=True)

def render_dashboard(data: dict) -> str:
    """生成现代化美观响应式的健身房实时空闲状态与一键预约仪表板页面"""
    # 授权状态检测与处理 (一机一码防护)
    auth_status = data.get("auth_status") or get_auth_status()
    is_licensed = auth_status.get("licensed", False)
    is_dev = auth_status.get("is_dev", False)
    hwid = _html(auth_status.get("hwid", ""))
    expire_at = _html(auth_status.get("expire_at", ""))

    if is_dev:
        license_badge = '<span class="status-pill" style="background: #f1f5f9; color: #475569; border: 1px solid #cbd5e1; cursor: pointer;" onclick="openLicenseModal()" title="源码开发环境">🛠️ 开发模式</span>'
    elif is_licensed:
        exp_short = expire_at[:10] if expire_at else "永久"
        license_badge = f'<span class="status-pill ok" style="cursor: pointer;" onclick="openLicenseModal()" title="已激活（有效期至：{expire_at}）">🛡️ 已激活 · {"永久" if not expire_at else "有效期至 " + exp_short}</span>'
    else:
        license_badge = '<span class="status-pill warn" style="background: #fef2f2; color: #dc2626; border: 1px solid #fecaca; cursor: pointer; font-weight: 700; animation: pulse 2s infinite;" onclick="openLicenseModal()" title="尚未激活，点击输入激活码">🔒 未激活</span>'

    license_modal_display = "flex" if (not is_licensed and not is_dev) else "none"

    groups = data.get("groups", [])
    stadium_name = _html(data.get("stadium_name", "厦大健身房"))
    area_name = _html(data.get("area_name", ""))
    query_time = _html(data.get("query_time", ""))
    info_msg = _html(data.get("info", ""))
    is_session_valid = data.get("session_valid", True)
    has_auth_params = data.get("has_auth_params", False)
    phpsessid_masked = _html(data.get("phpsessid", ""))
    cas_username = _html(data.get("cas_username", ""))

    scheduler_status = data.get("scheduler_status", {})
    target_config = data.get("target_config", {})
    scheduler_config = data.get("scheduler_config", {})
    is_sched_running = scheduler_status.get("running", False)
    current_target_time = _html(scheduler_config.get("target_time", "07:00:00"))
    current_pref_time = target_config.get("preferred_time", "19:30-21:00")
    safe_pref_time = _html(current_pref_time)
    weekly_enabled = scheduler_config.get("weekly_enabled", False)
    weekly_plan = scheduler_config.get("weekly_plan", {}) or {}
    date_overrides = scheduler_config.get("date_overrides", {}) or {}
    current_stadium_id = target_config.get("stadium_id", 16)
    current_venue_id = target_config.get("venue_id", 14)
    current_area_id = target_config.get("area_id", 67)
    current_user_range = _html(target_config.get("user_range", "[67]"))
    xiangan_selected = "selected" if current_stadium_id != 6 else ""
    siming_selected = "selected" if current_stadium_id == 6 else ""

    snipe_status = data.get("snipe_status", {})
    is_snipe_running = snipe_status.get("running", False)
    snipe_interval_buttons = []
    for seconds in SNIPE_POLL_INTERVAL_OPTIONS:
        is_default = seconds == SNIPE_DEFAULT_POLL_INTERVAL
        css_class = "time-chip active" if is_default else "time-chip"
        label = f"{seconds} 秒（默认）" if is_default else f"{seconds} 秒"
        snipe_interval_buttons.append(
            f'<button type="button" class="{css_class}" data-val="{seconds}" '
            f'onclick="setSnipeInterval({seconds})">{label}</button>'
        )
    snipe_interval_chips = "\n".join(snipe_interval_buttons)

    notify_config = data.get("notify_config", {})
    is_notify_enabled = bool(notify_config.get("enabled", False))
    notify_email = str(notify_config.get("email", "") or "")

    now = datetime.now()
    today_str = now.strftime("%Y-%m-%d")
    tomorrow_str = (now + timedelta(days=1)).strftime("%Y-%m-%d")
    after_tomorrow_str = (now + timedelta(days=2)).strftime("%Y-%m-%d")

    if current_stadium_id == 6:
        preset_times = [
            ("19:30-21:00", "⭐ 19:30-21:00 (晚场)"),
            ("18:30-19:20", "18:30-19:20 (傍晚)"),
            ("16:40-18:20", "16:40-18:20 (下午)"),
            ("14:30-16:10", "14:30-16:10 (午后)")
        ]
    else:
        preset_times = [
            ("19:30-21:00", "⭐ 19:30-21:00 (晚场)"),
            ("18:00-19:30", "18:00-19:30 (傍晚)"),
            ("16:30-18:00", "16:30-18:00 (下午)"),
            ("15:00-16:30", "15:00-16:30 (下午)"),
            ("13:30-15:00", "13:30-15:00 (午间)"),
            ("12:00-13:30", "12:00-13:30 (午间)"),
            ("10:30-12:00", "10:30-12:00 (上午)")
        ]

    sched_time_chips_html = "".join([
        f'<button type="button" class="time-chip {"active" if current_pref_time == t[0] else ""}" data-val="{t[0]}" onclick="setTimeChip(\'{t[0]}\')">{t[1]}</button>'
        for t in preset_times
    ])
    weekly_rows_html = "".join(
        f'<label for="weeklyDay{day}_1" style="align-self: center; font-weight: 600;">{name}</label>'
        + "".join(
            f'<input id="weeklyDay{day}_{i + 1}" class="form-input" list="weeklyTimeOptions" '
            f'aria-label="{name}第 {i + 1} 优先级预约时段" '
            f'placeholder="{"不预约（留空）" if i == 0 else f"备选 {i}（可选）"}" '
            f'value="{_html(_slot_at(weekly_plan.get(str(day)), i))}">'
            for i in range(MAX_PRIORITY_SLOTS))
        for day, name in enumerate(["周一", "周二", "周三", "周四", "周五", "周六", "周日"], 1)
    )
    weekly_options_html = "".join(f'<option value="{slot}"></option>' for slot, _ in preset_times)
    override_row_style = f"display: grid; grid-template-columns: minmax(0, 1fr) repeat({MAX_PRIORITY_SLOTS}, minmax(0, 1fr)) 32px; gap: 8px; margin-bottom: 6px;"
    override_rows_html = "".join(
        f'<div class="override-row" style="{override_row_style}">'
        f'<input type="date" class="form-input override-date" aria-label="指定入场日期" value="{_html(day)}">'
        + "".join(
            f'<input class="form-input override-slot" list="weeklyTimeOptions" '
            f'aria-label="指定日期第 {i + 1} 优先级时段" '
            f'placeholder="{"16:30-18:00" if i == 0 else f"备选 {i}（可选）"}" '
            f'value="{_html(_slot_at(slots, i))}">'
            for i in range(MAX_PRIORITY_SLOTS))
        + '<button type="button" class="btn-action" title="删除" onclick="this.parentElement.remove()">🗑️</button></div>'
        for day, slots in sorted(date_overrides.items())
    )
    snipe_time_chips_html = "".join([
        f'<button type="button" class="time-chip {"active" if current_pref_time == t[0] else ""}" data-val="{t[0]}" onclick="setSnipeTime(\'{t[0]}\')">{t[1]}</button>'
        for t in preset_times
    ])

    if is_session_valid:
        session_badge = '<span class="status-pill ok">● 登录有效</span>'
        top_bar_actions = f"""
            <div class="actions-group">
                <button type="button" class="btn-action" onclick="location.reload()" title="刷新当前场地余量">
                    🔄 刷新
                </button>
                <label class="auto-refresh-box" title="每 30 秒刷新场次余量并检查登录状态">
                    <input type="checkbox" id="autoRefreshToggle" onchange="toggleAutoRefresh(this.checked)" style="cursor: pointer;">
                    <span>每 30 秒刷新</span>
                </label>
                <a href="/login" class="btn-link" title="重新扫码登录或切换账号">
                    重新登录
                </a>
            </div>
        """
    else:
        session_badge = '<span class="status-pill warn">⚠️ 未登录</span>'
        top_bar_actions = f"""
            <div class="actions-group">
                <a href="/login" class="btn-action btn-primary" style="text-decoration: none; display: inline-flex; align-items: center; gap: 4px; font-weight: 600;" title="使用手机企业微信扫码登录">
                    📱 扫码登录
                </a>
                <button type="button" class="btn-action" onclick="location.reload()" title="刷新状态">
                    🔄 刷新
                </button>
            </div>
        """

    rows_html = ""
    for g in groups:
        for s in g.get("slots", []):
            avail = s.get("is_available", False)
            rem = s.get("remaining", 0)
            sel = s.get("selected", 0)
            max_c = s.get("max_count", 0)
            status_val = str(s.get("status", "")).lower()
            is_locked = s.get("is_locked", False) or (status_val == "locked") or (not avail and sel == 0)

            if is_locked:
                avail_cls = "locked"
                badge_text = "课程占用"
                capacity_display = f'<span style="color: #6d28d9; font-weight: 500;">教学课程占用</span>'
                progress_html = '<div class="progress-fill" style="width: 100%; background: #ddd6fe;" title="该时段为教学排课占用"></div>'
                btn_html = '<button class="btn-book locked" disabled title="该时段为学校体育课或场馆保留，暂不开放个人预约">课程占用</button>'
            elif avail:
                avail_cls = "avail"
                badge_text = f"剩余 {rem} 人"
                pct = int((sel / max_c * 100) if max_c > 0 else 0)
                bar_color = "#10b981" if rem > 10 else "#f59e0b"
                capacity_display = f"{sel} / {max_c} ({pct}%)"
                progress_html = f'<div class="progress-fill" style="width: {pct}%; background: {bar_color};"></div>'
                btn_html = (f'<button class="btn-book" data-interval-id="{_html(s.get("interval_id"))}" '
                            f'data-date="{_html(g.get("date"))}" data-time-range="{_html(g.get("time_range"))}" '
                            'onclick="bookSlot(this.dataset.intervalId, this.dataset.date, this.dataset.timeRange, this)">⚡ 立即预约</button>')
            else:
                avail_cls = "full"
                badge_text = "已约满"
                pct = int((sel / max_c * 100) if max_c > 0 else 0)
                bar_color = "#ef4444"
                capacity_display = f"{sel} / {max_c} ({pct}%)"
                progress_html = f'<div class="progress-fill" style="width: {pct}%; background: {bar_color};"></div>'
                btn_html = '<button class="btn-book" disabled title="该场次名额已被全部约满">已约满</button>'

            pref_tag = "<span class='pref-tag'>⭐ 设定的目标时段</span>" if g.get("is_preferred") else ""
            date_str = f"{_html(g.get('date'))} {_html(g.get('week_name'))}"
            time_str = _html(g.get('time_range'))

            rows_html += f"""
            <tr class="slot-row {avail_cls}">
                <td>
                    <div class="date-main">{date_str}</div>
                </td>
                <td>
                    <div class="time-main"><strong>{time_str}</strong> {pref_tag}</div>
                </td>
                <td>
                    <div class="capacity-box">
                        <div class="capacity-text">{capacity_display}</div>
                        <div class="progress-bar">
                            {progress_html}
                        </div>
                    </div>
                </td>
                <td>
                    <span class="badge {avail_cls}">{badge_text}</span>
                </td>
                <td>
                    {btn_html}
                </td>
            </tr>
            """

    if not rows_html:
        if not is_session_valid:
            rows_html = f'''<tr><td colspan="5" style="text-align: center; padding: 42px 16px;">
                <div style="max-width: 440px; margin: 0 auto; background: #ffffff; border: 1px solid #e2e8f0; border-radius: 16px; padding: 32px 24px; box-shadow: 0 4px 20px rgba(0,0,0,0.03);">
                    <div style="font-size: 34px; margin-bottom: 8px;">📱</div>
                    <div style="font-size: 18px; font-weight: 700; color: #0f172a; margin-bottom: 6px;">
                        请先登录以查看场地与预约
                    </div>
                    <div style="font-size: 13px; color: #64748b; margin-bottom: 20px; line-height: 1.5;">
                        当前未登录或登录已过期，请使用企业微信扫码或账号密码登录
                    </div>

                    <!-- 居中内嵌二维码 -->
                    <div style="display: flex; flex-direction: column; align-items: center; margin-bottom: 18px;">
                        <div style="width: 190px; height: 190px; border: 2px solid #e2e8f0; border-radius: 14px; padding: 10px; background: #fff; box-shadow: 0 4px 12px rgba(0,0,0,0.04); display: flex; align-items: center; justify-content: center;">
                            <img id="inlineQrImg" src="" alt="二维码加载中..." style="width: 100%; height: 100%; object-fit: contain; border-radius: 6px;">
                        </div>
                        <div id="inlineQrStatus" style="font-size: 13px; color: #0284c7; margin-top: 10px; font-weight: 500;">
                            正在加载登录二维码...
                        </div>
                        <button id="inlineRefreshBtn" onclick="initInlineQr()" style="display: none; margin-top: 8px; font-size: 12px; padding: 5px 14px; border-radius: 6px; border: 1px solid #cbd5e1; background: #f8fafc; cursor: pointer;">
                            🔄 刷新二维码
                        </button>
                    </div>

                    <div style="display: flex; justify-content: center; gap: 10px;">
                        <a href="/login" class="btn-action btn-primary" style="padding: 10px 24px; font-size: 14px; font-weight: 600; text-decoration: none; border-radius: 8px;">
                            📱 打开登录页
                        </a>
                    </div>

                    <!-- 账号密码登录区 -->
                    <form id="inlinePwForm" onsubmit="return inlinePwLogin(event)" style="margin: 22px auto 0; max-width: 320px; text-align: left;">
                        <div style="text-align: center; font-size: 12px; color: #94a3b8; margin-bottom: 10px;">—— 或使用统一身份认证账号密码登录 ——</div>
                        <input name="username" id="inlinePwUser" value="{cas_username}" placeholder="学号 / 工号" autocomplete="username" required
                               style="width: 100%; box-sizing: border-box; padding: 9px 12px; margin-bottom: 8px; border: 1px solid #cbd5e1; border-radius: 8px; font-size: 14px;">
                        <input name="password" id="inlinePwPass" type="password" placeholder="密码" autocomplete="current-password" required
                               style="width: 100%; box-sizing: border-box; padding: 9px 12px; margin-bottom: 8px; border: 1px solid #cbd5e1; border-radius: 8px; font-size: 14px;">
                        <label style="display: flex; align-items: center; gap: 6px; font-size: 12px; color: #475569; margin-bottom: 10px; cursor: pointer;">
                            <input type="checkbox" id="inlinePwRemember" checked style="cursor: pointer;"> 在本机保存账号密码，用于自动重新登录
                        </label>
                        <button type="submit" class="btn-action btn-primary" id="inlinePwBtn" style="width: 100%; margin-top: 0; padding: 10px; font-size: 14px; font-weight: 600; border-radius: 8px; cursor: pointer;">
                            🔑 账号密码登录
                        </button>
                        <div id="inlinePwMsg" style="font-size: 12px; color: #b91c1c; margin-top: 8px; min-height: 16px; text-align: center;"></div>
                    </form>

                    <!-- 更多选项折叠（避免干扰普通使用者） -->
                    <details style="margin-top: 24px; border-top: 1px dashed #e2e8f0; padding-top: 14px; text-align: center;">
                        <summary style="font-size: 12px; color: #94a3b8; cursor: pointer; user-select: none;">🛠️ 其他登录方式 ▾</summary>
                        <div style="display: flex; justify-content: center; gap: 8px; flex-wrap: wrap; margin-top: 12px;">
                            <button class="btn-action btn-success" onclick="reloginSession()" style="font-size: 12px; padding: 6px 14px;" title="使用已保存的登录信息尝试重新登录">
                                ⚡ 尝试重新登录
                            </button>
                            <button class="btn-action" onclick="harvestSession()" style="font-size: 12px; padding: 6px 14px;" title="通过桌面快捷方式启动微信小程序完成登录">
                                🔑 小程序登录
                            </button>
                            <button class="btn-action" onclick="setManualToken()" style="font-size: 12px; padding: 6px 14px;" title="手动填写登录凭证">
                                ✏️ 手动填写登录凭证
                            </button>
                        </div>
                    </details>
                </div>
            </td></tr>'''
        else:
            rows_html = '<tr><td colspan="5" style="text-align: center; color: #94a3b8; padding: 30px;">暂无开放场次数据，请检查网络或系统开放时间</td></tr>'

    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
    <meta charset="utf-8">
    <meta name="viewport" content="width=device-width, initial-scale=1">
    <title>{stadium_name} - 场次查询与预约</title>
    <style>
        :root {{
            --primary: #2563eb;
            --primary-hover: #1d4ed8;
            --success: #10b981;
            --success-hover: #059669;
            --bg: #f8fafc;
            --card-bg: #ffffff;
            --text-main: #0f172a;
            --text-sub: #64748b;
            --border: #e2e8f0;
        }}
        * {{ box-sizing: border-box; }}
        body {{
            font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif;
            background: var(--bg);
            color: var(--text-main);
            margin: 0;
            padding: 24px 16px;
        }}
        .container {{
            max-width: 960px;
            margin: 0 auto;
            background: var(--card-bg);
            border-radius: 16px;
            box-shadow: 0 10px 25px -5px rgba(0, 0, 0, 0.05), 0 8px 10px -6px rgba(0, 0, 0, 0.01);
            padding: 28px;
            border: 1px solid var(--border);
        }}
        .header {{
            display: flex;
            flex-wrap: wrap;
            align-items: center;
            justify-content: space-between;
            padding-bottom: 20px;
            border-bottom: 1px solid var(--border);
            gap: 12px;
        }}
        .title-row {{
            display: flex;
            align-items: center;
            gap: 14px;
            flex-wrap: wrap;
            margin-bottom: 6px;
        }}
        .title-row h1 {{
            margin: 0;
            font-size: 24px;
            font-weight: 700;
            display: flex;
            align-items: center;
            gap: 8px;
        }}
        .campus-switch-container {{
            display: inline-flex;
            background: #f1f5f9;
            border: 1px solid #cbd5e1;
            border-radius: 9999px;
            padding: 3px;
            gap: 3px;
            box-shadow: inset 0 1px 2px rgba(0, 0, 0, 0.05);
        }}
        .campus-toggle-btn {{
            border: none;
            background: transparent;
            padding: 5px 14px;
            font-size: 13px;
            font-weight: 500;
            color: #64748b;
            border-radius: 9999px;
            cursor: pointer;
            transition: all 0.2s cubic-bezier(0.4, 0, 0.2, 1);
            display: inline-flex;
            align-items: center;
            gap: 4px;
            user-select: none;
        }}
        .campus-toggle-btn:hover:not(.active) {{
            color: #1e293b;
            background: rgba(255, 255, 255, 0.8);
        }}
        .campus-toggle-btn.active {{
            background: #2563eb;
            color: #ffffff;
            font-weight: 700;
            box-shadow: 0 2px 6px rgba(37, 99, 235, 0.35);
        }}
        .subtitle {{
            color: var(--text-sub);
            font-size: 14px;
            margin: 0;
        }}
        .status-bar {{
            display: flex;
            align-items: center;
            gap: 12px;
            flex-wrap: wrap;
        }}
        .status-group {{
            display: flex;
            align-items: center;
            gap: 8px;
        }}
        .actions-group {{
            display: flex;
            align-items: center;
            gap: 8px;
            flex-wrap: wrap;
            padding-left: 10px;
            border-left: 1px solid var(--border);
        }}
        @media (max-width: 720px) {{
            .actions-group {{
                border-left: none;
                padding-left: 0;
            }}
        }}
        .status-pill {{
            padding: 5px 12px;
            border-radius: 20px;
            font-size: 13px;
            font-weight: 500;
            display: inline-flex;
            align-items: center;
            gap: 5px;
            user-select: none;
        }}
        .status-pill.ok {{ background: #ecfdf5; color: #065f46; border: 1px solid #a7f3d0; }}
        .status-pill.warn {{ background: #fffbeb; color: #92400e; border: 1px solid #fde68a; }}
        /* 自动化功能专属栏样式 */
        .feature-bar {{
            margin-top: 16px;
            margin-bottom: 6px;
            padding: 10px 16px;
            background: #f8fafc;
            border: 1px solid #e2e8f0;
            border-radius: 12px;
            display: flex;
            align-items: center;
            justify-content: space-between;
            flex-wrap: wrap;
            gap: 12px;
        }}
        .feature-left {{
            display: flex;
            align-items: center;
            gap: 10px;
            flex-wrap: wrap;
        }}
        .feature-title {{
            font-size: 13px;
            font-weight: 700;
            color: #334155;
            display: inline-flex;
            align-items: center;
            gap: 4px;
            padding-right: 4px;
        }}
        .btn-feature {{
            background: #ffffff;
            border: 1.5px solid #cbd5e1;
            color: #1e293b;
            padding: 7px 15px;
            border-radius: 8px;
            font-size: 13px;
            font-weight: 600;
            cursor: pointer;
            display: inline-flex;
            align-items: center;
            gap: 5px;
            transition: all 0.2s;
            box-shadow: 0 1px 2px rgba(0, 0, 0, 0.04);
        }}
        .btn-feature:hover {{
            border-color: #2563eb;
            color: #2563eb;
            background: #eff6ff;
            transform: translateY(-1px);
        }}
        .status-pill-running {{
            border: 1.5px solid #10b981;
            background: #ecfdf5;
            color: #065f46;
            font-size: 13px;
            font-weight: 700;
            padding: 6px 14px;
            border-radius: 20px;
            cursor: pointer;
            display: inline-flex;
            align-items: center;
            gap: 6px;
            transition: all 0.2s;
            box-shadow: 0 2px 5px rgba(16, 185, 129, 0.15);
        }}
        .status-pill-running:hover {{
            background: #d1fae5;
            transform: translateY(-1px);
        }}
        .status-pill-running.snipe {{
            border-color: #3b82f6;
            background: #eff6ff;
            color: #1d4ed8;
            box-shadow: 0 2px 5px rgba(59, 130, 246, 0.15);
        }}
        .status-pill-running.snipe:hover {{
            background: #dbeafe;
        }}
        .feature-tip {{
            font-size: 12px;
            color: #64748b;
        }}
        .auto-refresh-box {{
            display: inline-flex;
            align-items: center;
            gap: 5px;
            font-size: 13px;
            color: var(--text-sub);
            cursor: pointer;
            user-select: none;
            padding: 0 2px;
        }}
        .btn-link {{
            font-size: 13px;
            color: var(--text-sub);
            text-decoration: none;
            padding: 4px 6px;
            border-radius: 4px;
            transition: color 0.15s;
        }}
        .btn-link:hover {{
            color: #1e293b;
            text-decoration: underline;
        }}
        .btn-action {{
            background: white;
            border: 1px solid var(--border);
            color: var(--text-main);
            padding: 7px 14px;
            border-radius: 8px;
            font-size: 13px;
            cursor: pointer;
            transition: all 0.2s;
            font-weight: 500;
        }}
        .btn-action:hover {{ background: #f1f5f9; border-color: #cbd5e1; }}
        .btn-primary {{
            background: var(--primary);
            color: white;
            border: none;
        }}
        .btn-primary:hover {{ background: var(--primary-hover); }}
        .btn-success {{
            background: #10b981;
            color: white;
            border: 1px solid #059669;
        }}
        .btn-success:hover {{
            background: #059669;
            color: white;
        }}
        
        table {{
            width: 100%;
            border-collapse: collapse;
            margin-top: 20px;
        }}
        th {{
            background: #f8fafc;
            color: var(--text-sub);
            font-weight: 600;
            font-size: 13px;
            text-transform: uppercase;
            letter-spacing: 0.05em;
            padding: 12px 14px;
            text-align: left;
            border-bottom: 1px solid var(--border);
        }}
        td {{
            padding: 14px;
            border-bottom: 1px solid var(--border);
            font-size: 14px;
            vertical-align: middle;
        }}
        .slot-row:hover {{
            background: #f8fafc;
        }}
        .slot-row.avail {{
            background: #f0fdf440;
        }}
        .date-main {{ font-weight: 600; color: #334155; }}
        .time-main {{ font-size: 15px; }}
        .pref-tag {{
            background: #fef3c7;
            color: #b45309;
            font-size: 11px;
            padding: 2px 7px;
            border-radius: 4px;
            font-weight: 600;
            margin-left: 6px;
        }}
        .capacity-box {{ width: 140px; }}
        .capacity-text {{ font-size: 12px; color: var(--text-sub); margin-bottom: 4px; }}
        .progress-bar {{
            height: 6px;
            background: #e2e8f0;
            border-radius: 3px;
            overflow: hidden;
        }}
        .progress-fill {{ height: 100%; transition: width 0.3s ease; }}
        .badge {{
            display: inline-block;
            padding: 4px 10px;
            border-radius: 12px;
            font-size: 12px;
            font-weight: 600;
        }}
        .badge.avail {{ background: #dcfce7; color: #15803d; }}
        .badge.full {{ background: #fee2e2; color: #b91c1c; }}
        .badge.locked {{ background: #ede9fe; color: #6d28d9; border: 1px solid #ddd6fe; }}
        .slot-row.locked {{ background: rgba(245, 243, 255, 0.45); }}
        .btn-book.locked {{ background: #f1f5f9 !important; color: #64748b !important; border: 1px solid #cbd5e1; cursor: not-allowed; }}
        
        .btn-book {{
            background: var(--success);
            color: white;
            border: none;
            padding: 8px 16px;
            border-radius: 8px;
            font-size: 13px;
            font-weight: 600;
            cursor: pointer;
            transition: all 0.2s;
            display: inline-flex;
            align-items: center;
            gap: 4px;
        }}
        .btn-book:hover:not(:disabled) {{
            background: var(--success-hover);
            transform: translateY(-1px);
            box-shadow: 0 4px 6px -1px rgba(16, 185, 129, 0.2);
        }}
        .btn-book:disabled {{
            background: #cbd5e1;
            color: #64748b;
            cursor: not-allowed;
            transform: none;
            box-shadow: none;
        }}
        .footer {{
            margin-top: 24px;
            display: flex;
            justify-content: space-between;
            align-items: center;
            font-size: 13px;
            color: var(--text-sub);
            padding-top: 16px;
            border-top: 1px solid var(--border);
        }}
        #toast {{
            position: fixed;
            bottom: 24px;
            right: 24px;
            padding: 14px 20px;
            border-radius: 10px;
            background: #1e293b;
            color: white;
            font-size: 14px;
            box-shadow: 0 10px 15px -3px rgba(0,0,0,0.2);
            display: none;
            z-index: 1000;
            animation: fadeIn 0.3s;
        }}
        @keyframes fadeIn {{ from {{ opacity: 0; transform: translateY(10px); }} to {{ opacity: 1; transform: translateY(0); }} }}

        /* 定时预约模态框样式 */
        .modal-overlay {{
            position: fixed;
            top: 0;
            left: 0;
            width: 100%;
            height: 100%;
            background: rgba(15, 23, 42, 0.65);
            backdrop-filter: blur(5px);
            display: flex;
            align-items: center;
            justify-content: center;
            z-index: 1100;
            padding: 16px;
            box-sizing: border-box;
            animation: fadeIn 0.2s ease;
        }}
        .modal-card {{
            background: #ffffff;
            width: 100%;
            max-width: 620px;
            max-height: 90vh;
            border-radius: 18px;
            box-shadow: 0 25px 50px -12px rgba(0, 0, 0, 0.35);
            display: flex;
            flex-direction: column;
            overflow: hidden;
            animation: slideUp 0.25s ease;
        }}
        @keyframes slideUp {{
            from {{ opacity: 0; transform: translateY(16px); }}
            to {{ opacity: 1; transform: translateY(0); }}
        }}
        .modal-header {{
            padding: 18px 24px;
            border-bottom: 1px solid #e2e8f0;
            display: flex;
            justify-content: space-between;
            align-items: center;
            background: #ffffff;
        }}
        .modal-close-btn {{
            background: none;
            border: none;
            font-size: 20px;
            color: #94a3b8;
            cursor: pointer;
            padding: 4px 8px;
            border-radius: 6px;
            transition: all 0.2s;
        }}
        .modal-close-btn:hover {{
            background: #f1f5f9;
            color: #1e293b;
        }}
        .modal-body {{
            padding: 20px 24px;
            overflow-y: auto;
            flex: 1;
        }}
        .modal-footer {{
            padding: 14px 24px;
            border-top: 1px solid #e2e8f0;
            background: #f8fafc;
            display: flex;
            justify-content: space-between;
            align-items: center;
            flex-wrap: wrap;
            gap: 10px;
        }}
        /* iOS 风格滑动开关 */
        .switch-toggle {{
            position: relative;
            display: inline-block;
            width: 46px;
            height: 25px;
            vertical-align: middle;
        }}
        .switch-toggle input {{
            opacity: 0;
            width: 0;
            height: 0;
        }}
        .switch-slider {{
            position: absolute;
            cursor: pointer;
            top: 0;
            left: 0;
            right: 0;
            bottom: 0;
            background-color: #cbd5e1;
            transition: .25s ease;
            border-radius: 25px;
        }}
        .switch-slider:before {{
            position: absolute;
            content: "";
            height: 19px;
            width: 19px;
            left: 3px;
            bottom: 3px;
            background-color: #ffffff;
            transition: .25s ease;
            border-radius: 50%;
            box-shadow: 0 2px 4px rgba(0,0,0,0.18);
        }}
        .switch-toggle input:checked + .switch-slider {{
            background-color: #10b981;
        }}
        .switch-toggle input:checked + .switch-slider:before {{
            transform: translateX(21px);
        }}
        .rule-banner {{
            background: #eff6ff;
            border: 1px solid #bfdbfe;
            border-radius: 12px;
            padding: 13px 16px;
            margin-bottom: 16px;
        }}
        .status-summary-card {{
            background: #f8fafc;
            border: 1px solid #e2e8f0;
            border-radius: 10px;
            padding: 12px 16px;
            margin-bottom: 16px;
        }}
        .form-group {{
            margin-bottom: 16px;
        }}
        .form-label {{
            font-size: 13px;
            font-weight: 600;
            color: #1e293b;
            display: flex;
            justify-content: space-between;
            align-items: center;
            margin-bottom: 6px;
        }}
        .venue-cards-grid {{
            display: grid;
            grid-template-columns: 1fr 1fr;
            gap: 12px;
            margin-top: 6px;
        }}
        .venue-card {{
            border: 2px solid #e2e8f0;
            border-radius: 12px;
            padding: 12px 14px;
            cursor: pointer;
            transition: all 0.2s;
            display: flex;
            align-items: center;
            gap: 10px;
            background: #ffffff;
        }}
        .venue-card:hover {{
            border-color: #93c5fd;
            background: #f8fafc;
        }}
        .venue-card.selected {{
            border-color: #2563eb;
            background: #eff6ff;
        }}
        .venue-card-title {{
            font-size: 14px;
            font-weight: 700;
            color: #0f172a;
        }}
        .venue-card-desc {{
            font-size: 12px;
            color: #64748b;
            margin-top: 2px;
        }}
        .time-chips-wrap {{
            display: flex;
            flex-wrap: wrap;
            gap: 6px;
            margin-top: 6px;
        }}
        .time-chip {{
            background: #f1f5f9;
            border: 1px solid #cbd5e1;
            border-radius: 6px;
            padding: 5px 10px;
            font-size: 12px;
            cursor: pointer;
            color: #334155;
            transition: all 0.15s;
        }}
        .time-chip:hover {{
            background: #2563eb;
            color: white;
            border-color: #2563eb;
        }}
        .time-chip.active {{
            background: #2563eb !important;
            color: #ffffff !important;
            border-color: #2563eb !important;
            font-weight: 700;
            box-shadow: 0 2px 6px rgba(37, 99, 235, 0.28);
        }}
        .form-input {{
            width: 100%;
            padding: 9px 12px;
            border: 1px solid #cbd5e1;
            border-radius: 8px;
            font-size: 13px;
            box-sizing: border-box;
            outline: none;
            transition: border-color 0.2s;
        }}
        .form-input:focus {{
            border-color: #2563eb;
        }}
        .pulse-dot {{
            width: 8px;
            height: 8px;
            border-radius: 50%;
            display: inline-block;
            animation: pulse 1.5s infinite;
        }}

        /* 全局现代拟态对话框样式 (彻底告别8080端口抬头，零阻塞高颜值) */
        .custom-dialog-overlay {{
            position: fixed;
            top: 0;
            left: 0;
            width: 100%;
            height: 100%;
            background: rgba(15, 23, 42, 0.68);
            backdrop-filter: blur(6px);
            -webkit-backdrop-filter: blur(6px);
            display: flex;
            align-items: center;
            justify-content: center;
            z-index: 2000;
            padding: 16px;
            box-sizing: border-box;
            animation: dialogFadeIn 0.2s ease-out;
        }}
        @keyframes dialogFadeIn {{
            from {{ opacity: 0; }}
            to {{ opacity: 1; }}
        }}
        .custom-dialog-card {{
            background: #ffffff;
            border-radius: 16px;
            max-width: 460px;
            width: 100%;
            box-shadow: 0 25px 50px -12px rgba(0, 0, 0, 0.35), 0 0 0 1px rgba(0, 0, 0, 0.05);
            padding: 24px;
            box-sizing: border-box;
            animation: dialogPopIn 0.22s cubic-bezier(0.16, 1, 0.3, 1);
            text-align: left;
        }}
        @keyframes dialogPopIn {{
            from {{ opacity: 0; transform: scale(0.94) translateY(8px); }}
            to {{ opacity: 1; transform: scale(1) translateY(0); }}
        }}
        .custom-dialog-header {{
            display: flex;
            align-items: center;
            gap: 12px;
            margin-bottom: 12px;
        }}
        .custom-dialog-icon {{
            font-size: 24px;
            line-height: 1;
            display: inline-flex;
            align-items: center;
            justify-content: center;
            width: 44px;
            height: 44px;
            border-radius: 12px;
            background: #f1f5f9;
            flex-shrink: 0;
        }}
        .custom-dialog-icon.success {{ background: #dcfce7; }}
        .custom-dialog-icon.warning {{ background: #fef3c7; }}
        .custom-dialog-icon.error {{ background: #fee2e2; }}
        .custom-dialog-icon.info {{ background: #eff6ff; }}
        .custom-dialog-title {{
            margin: 0;
            font-size: 17px;
            font-weight: 700;
            color: #0f172a;
            line-height: 1.3;
        }}
        .custom-dialog-content {{
            font-size: 14px;
            color: #475569;
            line-height: 1.6;
            margin-bottom: 18px;
            word-break: break-word;
            white-space: pre-wrap;
        }}
        .custom-dialog-input-wrap {{
            margin-bottom: 18px;
        }}
        .custom-dialog-input {{
            width: 100%;
            padding: 10px 14px;
            border: 1.5px solid #cbd5e1;
            border-radius: 8px;
            font-size: 13px;
            box-sizing: border-box;
            outline: none;
            transition: border-color 0.2s;
            font-family: inherit;
        }}
        .custom-dialog-input:focus {{
            border-color: #2563eb;
        }}
        .custom-dialog-footer {{
            display: flex;
            justify-content: flex-end;
            align-items: center;
            gap: 10px;
        }}
        .dialog-btn {{
            padding: 8px 18px;
            border-radius: 8px;
            font-size: 13px;
            font-weight: 600;
            cursor: pointer;
            transition: all 0.15s ease;
            border: 1px solid transparent;
        }}
        .dialog-btn-cancel {{
            background: #f1f5f9;
            border-color: #cbd5e1;
            color: #475569;
        }}
        .dialog-btn-cancel:hover {{
            background: #e2e8f0;
            color: #1e293b;
        }}
        .dialog-btn-confirm {{
            background: #2563eb;
            color: #ffffff;
        }}
        .dialog-btn-confirm:hover {{
            background: #1d4ed8;
            transform: translateY(-1px);
            box-shadow: 0 4px 6px -1px rgba(37, 99, 235, 0.25);
        }}
        .dialog-btn-confirm.danger {{
            background: #dc2626;
        }}
        .dialog-btn-confirm.danger:hover {{
            background: #b91c1c;
            box-shadow: 0 4px 6px -1px rgba(220, 38, 38, 0.25);
        }}
        .dialog-btn-confirm.success {{
            background: #10b981;
        }}
        .dialog-btn-confirm.success:hover {{
            background: #059669;
            box-shadow: 0 4px 6px -1px rgba(16, 185, 129, 0.25);
        }}
        .dialog-btn:disabled {{
            opacity: 0.55;
            cursor: not-allowed !important;
            pointer-events: none;
            box-shadow: none !important;
            transform: none !important;
        }}
        .dialog-close-btn {{
            background: none;
            border: none;
            font-size: 18px;
            color: #94a3b8;
            cursor: pointer;
            padding: 4px;
            line-height: 1;
            border-radius: 6px;
            transition: all 0.15s ease;
        }}
        /* 我的预约弹窗与列表样式 */
        .order-tab-btn {{
            padding: 6px 14px;
            border-radius: 8px;
            border: 1px solid #e2e8f0;
            background: #f8fafc;
            color: #475569;
            font-size: 13px;
            font-weight: 600;
            cursor: pointer;
            transition: all .2s;
        }}
        .order-tab-btn:hover {{
            background: #f1f5f9;
            border-color: #cbd5e1;
        }}
        .order-tab-btn.active {{
            background: #2563eb;
            color: #ffffff;
            border-color: #2563eb;
            box-shadow: 0 1px 3px rgba(37,99,235,0.25);
        }}
        .order-card {{
            background: #ffffff;
            border: 1.5px solid #e2e8f0;
            border-radius: 12px;
            padding: 14px 16px;
            transition: all .2s;
            box-shadow: 0 1px 2px rgba(0,0,0,0.03);
            text-align: left;
        }}
        .order-card:hover {{
            border-color: #93c5fd;
            box-shadow: 0 4px 12px rgba(37,99,235,0.06);
        }}
        .order-card.active-order {{
            border-color: #86efac;
            background: linear-gradient(180deg, #f0fdf4 0%, #ffffff 60%);
        }}
    </style>
</head>
<body>
    <div class="container">
        <div class="header">
            <div class="title-group">
                <div class="title-row">
                    <h1>🏋️ {stadium_name}</h1>
                    <div class="campus-switch-container" title="快速切换当前查询与预约的校区">
                        <button type="button" class="campus-toggle-btn {'active' if current_stadium_id != 6 else ''}" onclick="switchCampus('xiangan')">
                            <span>🏢 翔安校区</span>
                        </button>
                        <button type="button" class="campus-toggle-btn {'active' if current_stadium_id == 6 else ''}" onclick="switchCampus('siming')">
                            <span>🏛️ 思明校区</span>
                        </button>
                    </div>
                </div>
                <p class="subtitle">{area_name} · 查看可预约场次，选择时段后提交预约</p>
            </div>
            <div class="status-bar">
                <div class="status-group">
                    {license_badge}
                    {session_badge}
                </div>
                {top_bar_actions}
            </div>
        </div>

        <!-- 下一栏：功能专属栏（定时预约 与 余量监测） -->
        <div class="feature-bar">
            <div class="feature-left">
                <span class="feature-title">⚡ 自动化功能</span>
                <!-- 定时预约按钮：未运行时展示常规按钮，运行时展示高亮活动状态 -->
                <button type="button" class="btn-feature" id="featureSchedBtn" onclick="openSchedulerModal()" style="display: {'none' if is_sched_running else 'inline-flex'};" title="按设定时间自动提交预约">
                    ⏰ 定时预约
                </button>
                <button type="button" class="status-pill-running" id="featureSchedActiveBtn" onclick="openSchedulerModal()" style="display: {'inline-flex' if is_sched_running else 'none'};" title="定时任务已开启，点击查看状态或停止任务">
                    <span class="pulse-dot" style="background: #10b981;"></span>
                    <span>🟢 定时任务已开启 (点击查看)</span>
                </button>

                <!-- 余量监测按钮：未运行时展示常规按钮，运行时展示高亮活动状态 -->
                <button type="button" class="btn-feature" id="featureSnipeBtn" onclick="openSnipeModal()" style="display: {'none' if is_snipe_running else 'inline-flex'};" title="定期检查空余名额，发现名额后自动尝试预约">
                    🎯 余量监测
                </button>
                <button type="button" class="status-pill-running snipe" id="featureSnipeActiveBtn" onclick="openSnipeModal()" style="display: {'inline-flex' if is_snipe_running else 'none'};" title="余量监测进行中，点击查看任务状态或停止">
                    <span class="pulse-dot" style="background: #2563eb;"></span>
                    <span>🟢 余量监测中 (点击查看)</span>
                </button>

                <!-- 抢票结果通知设置按钮 -->
                <button type="button" class="btn-feature" id="featureNotifyBtn" onclick="openNotifyModal()" title="设置预约结果通知" style="display: inline-flex; align-items: center; gap: 6px;">
                    <span>🔔 通知提醒</span>
                    <span id="featureNotifyStatusBadge" style="font-size: 11px; padding: 1px 6px; border-radius: 8px; font-weight: 600; {'background: #dcfce7; color: #15803d;' if is_notify_enabled else 'background: #f1f5f9; color: #64748b;'}">{'🟢 已开启' if is_notify_enabled else '⚪ 未开启'}</span>
                </button>

                <!-- 查看我的预约快捷入口 -->
                <button type="button" class="btn-feature" id="featureMyOrdersBtn" onclick="openMyOrdersModal()" title="查看我的预约记录与有效场次" style="display: inline-flex; align-items: center; gap: 6px;">
                    <span>📋 我的预约</span>
                    <span id="featureMyOrdersBadge" style="font-size: 11px; padding: 1px 6px; border-radius: 8px; font-weight: 600; background: #eff6ff; color: #2563eb;">查询</span>
                </button>
            </div>
            <div class="feature-tip">
                <span>💡 <strong>定时预约</strong>：按计划提交 ｜ <strong>余量监测</strong>：发现名额后尝试预约 ｜ <strong>通知设置</strong>：接收预约结果 ｜ <strong>我的预约</strong>：查看有效场次</span>
            </div>
        </div>

        <table>
            <thead>
                <tr>
                    <th>预约日期</th>
                    <th>预约时段</th>
                    <th>已约 / 总名额</th>
                    <th>状态</th>
                    <th>操作</th>
                </tr>
            </thead>
            <tbody>
                {rows_html}
            </tbody>
        </table>

        <div class="footer">
            <span>最后查询时间: {query_time}</span>
            <div style="font-size: 12px; color: var(--text-sub);">
                场次数据以场馆系统返回结果为准
            </div>
        </div>
    </div>

    <div id="toast"></div>

    <!-- 全局通用高颜值拟态对话框 (彻底替代原生 alert / confirm / prompt，无8080端口抬头) -->
    <div id="customDialogModal" class="custom-dialog-overlay" style="display: none;">
        <div class="custom-dialog-card">
            <div class="custom-dialog-header">
                <div style="display: flex; align-items: center; gap: 12px; flex: 1;">
                    <div id="customDialogIcon" class="custom-dialog-icon">💡</div>
                    <h3 id="customDialogTitle" class="custom-dialog-title">提示</h3>
                </div>
                <button type="button" class="dialog-close-btn" id="customDialogCloseBtn" onclick="_closeCustomDialog(false)" title="关闭">✕</button>
            </div>
            <div id="customDialogContent" class="custom-dialog-content"></div>
            <div id="customDialogInputWrap" class="custom-dialog-input-wrap" style="display: none;">
                <input type="text" id="customDialogInput" class="custom-dialog-input" placeholder="">
            </div>
            <div class="custom-dialog-footer" id="customDialogButtons">
                <button type="button" class="dialog-btn dialog-btn-cancel" id="customDialogCancelBtn">取消</button>
                <button type="button" class="dialog-btn dialog-btn-confirm" id="customDialogConfirmBtn">确定</button>
            </div>
        </div>
    </div>

    <!-- 邮箱与微信 bot 独立通知 -->
    <div id="notifyModal" class="modal-overlay" style="display: none;">
        <div class="modal-card" style="max-width: 520px; max-height: 90vh; overflow-y: auto;">
            <div class="modal-header">
                <div style="display: flex; align-items: center; gap: 10px;">
                    <span style="font-size: 24px;">🔔</span>
                    <div>
                        <h2 style="font-size: 17px; font-weight: 700; color: #0f172a; margin: 0;">预约通知设置</h2>
                    </div>
                </div>
                <button type="button" class="modal-close-btn" onclick="closeNotifyModal()" title="关闭">✕</button>
            </div>

            <div class="modal-body">
                <!-- 通知说明横幅 -->
                <div class="rule-banner" style="background: #f0fdf4; border: 1.5px solid #bbf7d0; padding: 10px 14px;">
                    <div style="color: #15803d; font-size: 13px; display: flex; align-items: center; gap: 6px;">
                        <span>✨</span>
                        <span>邮箱与微信 bot 可单独使用，也可同时接收通知。</span>
                    </div>
                </div>

                <!-- 通知总开关 -->
                <div style="margin: 16px 0; padding: 14px 16px; background: #f8fafc; border-radius: 12px; border: 1px solid #e2e8f0; display: flex; justify-content: space-between; align-items: center;">
                    <div>
                        <div style="font-weight: 700; font-size: 14px; color: #1e293b;">通知提醒总开关</div>
                        <div style="font-size: 12px; color: #64748b; margin-top: 2px;">接收预约结果和任务异常通知</div>
                    </div>
                    <label class="switch-toggle" title="切换通知开关">
                        <input type="checkbox" id="notifySwitch" {'checked' if is_notify_enabled else ''}>
                        <span class="switch-slider"></span>
                    </label>
                </div>

                <!-- 邮箱地址输入 -->
                <div class="form-group" style="margin-bottom: 16px;">
                    <label class="form-label" for="notifyEmailInput">
                        <span>接收通知的邮箱:</span>
                        <span style="font-size: 11px; color: #2563eb; font-weight: normal;">支持 QQ / 163 / 厦大校园邮箱</span>
                    </label>
                    <input type="email" id="notifyEmailInput" value="{escape(notify_email, quote=True)}" placeholder="例如: 123456789@qq.com" style="width: 100%; box-sizing: border-box; padding: 10px 14px; border: 1.5px solid #cbd5e1; border-radius: 8px; font-size: 14px; outline: none; transition: border-color .2s;" onfocus="this.style.borderColor='#2563eb'" onblur="this.style.borderColor='#cbd5e1'">
                    <p style="font-size: 12px; color: #64748b; margin: 6px 0 0 0;">
                        填写即接收邮件；留空则不发送邮件。
                    </p>
                </div>

                <div style="background: #f0fdf4; border: 1px solid #bbf7d0; border-radius: 10px; padding: 12px; font-size: 13px; line-height: 1.6;">
                    <label style="display: flex; align-items: center; gap: 8px; font-weight: 700;">
                        <input type="checkbox" id="notifyWechatSwitch">微信 bot 通知（ClawBot）
                    </label>
                    <p style="font-size: 12px; color: #475569; margin: 6px 0;">扫码连接后，用扫码账号向 bot 发一条消息完成绑定。登录过期时需重新连接。</p>
                    <div style="display: flex; flex-wrap: wrap; gap: 8px;">
                        <button type="button" class="btn-action" id="wechatConnectBtn" onclick="wechatAction('login')">扫码连接</button>
                        <button type="button" class="btn-action" onclick="wechatAction('resume')">恢复连接</button>
                        <button type="button" class="btn-action" onclick="wechatAction('disconnect')">断开连接</button>
                    </div>
                    <p id="wechatNotifyStatus" role="status" style="margin: 8px 0 0;">尚未连接微信 bot</p>
                    <img id="wechatNotifyQr" alt="微信 bot 登录二维码" style="display: none; width: 200px; max-width: 100%; margin: 8px auto;">
                    <div id="wechatVerifyBox" style="display: none; margin-top: 8px;">
                        <label for="wechatVerifyCode">手机微信显示的配对码</label>
                        <div style="display: flex; gap: 8px; margin-top: 4px;">
                            <input id="wechatVerifyCode" inputmode="numeric" autocomplete="off" maxlength="12" style="width: 100%; min-width: 0;">
                            <button type="button" class="btn-action" onclick="wechatAction('verify')">提交</button>
                        </div>
                    </div>
                </div>
            </div>

            <div class="modal-footer">
                <button type="button" class="btn-action" id="btnTestNotify" onclick="sendTestNotification()" style="font-size: 13px; padding: 8px 14px; display: inline-flex; align-items: center; gap: 6px;" title="测试当前填写的邮箱和已开启的微信通道">
                    <span>🧪 发送测试通知</span>
                </button>
                <div style="display: flex; gap: 10px;">
                    <button type="button" class="dialog-btn dialog-btn-cancel" onclick="closeNotifyModal()">取消</button>
                    <button type="button" class="dialog-btn dialog-btn-confirm" id="btnSaveNotify" onclick="saveNotificationSettings()">保存设置</button>
                </div>
            </div>
        </div>
    </div>

    <!-- 查看我的预约模态框 -->
    <div id="myOrdersModal" class="modal-overlay" style="display: none;">
        <div class="modal-card" style="max-width: 640px; max-height: 85vh; display: flex; flex-direction: column;">
            <div class="modal-header" style="flex-shrink: 0;">
                <div style="display: flex; align-items: center; gap: 10px;">
                    <span style="font-size: 24px;">📋</span>
                    <div>
                        <h2 style="font-size: 17px; font-weight: 700; color: #0f172a; margin: 0;">我的预约记录</h2>
                        <p style="font-size: 12px; color: #64748b; margin: 3px 0 0 0;">查看预约成功的有效场次及历史记录</p>
                    </div>
                </div>
                <button type="button" class="modal-close-btn" onclick="closeMyOrdersModal()" title="关闭">✕</button>
            </div>

            <div style="padding: 12px 20px; background: #ffffff; border-bottom: 1px solid #f1f5f9; display: flex; justify-content: space-between; align-items: center; flex-shrink: 0;">
                <div style="display: flex; gap: 8px;">
                    <button type="button" class="order-tab-btn active" id="tabOrderActive" onclick="filterMyOrders('active')">🟢 预约有效 (<span id="countOrderActive">0</span>)</button>
                    <button type="button" class="order-tab-btn" id="tabOrderAll" onclick="filterMyOrders('all')">全部记录 (<span id="countOrderAll">0</span>)</button>
                </div>
                <button type="button" class="btn-action" onclick="fetchMyOrders(true)" id="btnRefreshOrders" style="font-size: 12px; padding: 4px 12px; display: inline-flex; align-items: center; gap: 4px;" title="拉取最新预约状态">
                    <span>🔄 刷新列表</span>
                </button>
            </div>

            <div class="modal-body" id="myOrdersBody" style="overflow-y: auto; flex: 1; padding: 16px 20px; min-height: 200px;">
                <div id="myOrdersLoading" style="text-align: center; padding: 40px 0; color: #64748b; font-size: 13px;">
                    <div style="font-size: 24px; margin-bottom: 8px;">⏳</div>
                    <div>正在获取预约记录，请稍候...</div>
                </div>
                <div id="myOrdersList" style="display: none; display: flex; flex-direction: column; gap: 12px;"></div>
                <div id="myOrdersEmpty" style="display: none; text-align: center; padding: 45px 0; color: #94a3b8;">
                    <div style="font-size: 36px; margin-bottom: 8px;">📭</div>
                    <div style="font-size: 14px; font-weight: 600; color: #64748b;">暂无相关预约记录</div>
                    <div style="font-size: 12px; color: #94a3b8; margin-top: 4px;">您可以选择场次立即预约，或设置定时预约。</div>
                </div>
            </div>

            <div class="modal-footer" style="flex-shrink: 0; justify-content: space-between;">
                <div style="font-size: 12px; color: #64748b;" id="myOrdersSummaryText">
                    共获取到 0 场记录
                </div>
                <button type="button" class="btn-action" onclick="closeMyOrdersModal()">关闭</button>
            </div>
        </div>
    </div>

    <!-- 定时预约可视化设置与后台守护模态框 -->
    <div id="schedulerModal" class="modal-overlay" style="display: none;">
        <div class="modal-card">
            <div class="modal-header">
                <div style="display: flex; align-items: center; gap: 10px;">
                    <span style="font-size: 24px;">⏰</span>
                    <div>
                        <h2 style="font-size: 17px; font-weight: 700; color: #0f172a; margin: 0;">定时预约</h2>
                        <p style="font-size: 12px; color: #64748b; margin: 3px 0 0 0;">按设定时间自动提交预约，具体日期与时段以当前计划为准</p>
                    </div>
                </div>
                <button type="button" class="modal-close-btn" onclick="closeSchedulerModal()" title="关闭">✕</button>
            </div>

            <div class="modal-body">
                <!-- 业务规则说明横幅 (已删除5分钟自检与防休眠技术冗余介绍) -->
                <div class="rule-banner">
                    <div style="font-weight: 700; color: #1e3a8a; margin-bottom: 5px; display: flex; align-items: center; gap: 6px;">
                        <span>💡</span>
                        <span>预约规则说明</span>
                    </div>
                    <div style="color: #1e40af; font-size: 13px; line-height: 1.6;">
                        系统支持填写<strong>准确执行时间</strong>，也可点击右侧按钮生成 <strong>07:01–07:02 的随机预估时间</strong>；具体执行以当前设置为准。<br>
                        <em>例如：使用默认设置时，周一执行的任务预约周二入场。</em>
                    </div>
                </div>

                <!-- 当前预约详情卡片 (正在预约时高亮展示) -->
                <div id="bookingInfoCard" style="display: {'block' if is_sched_running else 'none'}; background: #f0fdf4; border: 1.5px solid #86efac; border-radius: 12px; padding: 14px 16px; margin-bottom: 16px;">
                    <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 10px;">
                        <div style="display: flex; align-items: center; gap: 8px;">
                            <span class="pulse-dot" style="background: #10b981;"></span>
                            <span style="font-weight: 700; font-size: 14px; color: #166534;">🟢 定时任务已开启</span>
                        </div>
                        <span style="font-size: 12px; color: #15803d; font-weight: 600; background: #dcfce7; padding: 2px 8px; border-radius: 10px;">后台运行中</span>
                    </div>
                    <div style="display: grid; grid-template-columns: 1fr 1fr; gap: 8px; font-size: 13px; color: #1e293b;">
                        <div><strong>📍 预约地点:</strong> <span id="infoStadiumName">{stadium_name}</span></div>
                        <div><strong>🕒 目标时段:</strong> <span id="infoPrefTime">{safe_pref_time}</span></div>
                        <div><strong>📅 入场日期:</strong> <span id="infoVisitDate">—</span></div>
                        <div><strong>⏰ 执行时间:</strong> <span id="infoRunAt">—</span></div>
                    </div>
                    <div id="infoStatusDesc" style="font-size: 12px; color: #15803d; margin-top: 10px; padding-top: 8px; border-top: 1px dashed #bbf7d0;">
                        {_html(scheduler_status.get('status_text', '将按当前计划执行预约，请查看下次执行时间'))}
                    </div>
                </div>

                <!-- 表单项 1: 想去的地点选择 (用户能够修改想去的地点) -->
                <div class="form-group">
                    <div class="form-label">
                        <span>📍 预约场馆</span>
                        <span style="font-size: 12px; font-weight: normal; color: #64748b;">点击卡片即可切换</span>
                    </div>
                    <div class="venue-cards-grid">
                        <div class="venue-card {xiangan_selected}" id="cardVenueXiangan" onclick="selectVenuePreset('xiangan')">
                            <div style="font-size: 20px;">🏢</div>
                            <div>
                                <div class="venue-card-title">翔安校区健身房</div>
                                <div class="venue-card-desc">爱秋体育馆健身房 · 一楼力量与器械区</div>
                            </div>
                        </div>
                        <div class="venue-card {siming_selected}" id="cardVenueSiming" onclick="selectVenuePreset('siming')">
                            <div style="font-size: 20px;">🏛️</div>
                            <div>
                                <div class="venue-card-title">思明校区健身房</div>
                                <div class="venue-card-desc">思明校区健身房 · 综合体能训练区</div>
                            </div>
                        </div>
                    </div>
                    <input type="hidden" id="schedStadiumId" value="{current_stadium_id}">
                    <input type="hidden" id="schedStadiumName" value="{stadium_name}">
                    <input type="hidden" id="schedAreaName" value="{area_name}">
                    <input type="hidden" id="schedVenueId" value="{current_venue_id}">
                    <input type="hidden" id="schedAreaId" value="{current_area_id}">
                    <input type="hidden" id="schedUserRange" value="{current_user_range}">
                </div>

                <div class="form-group">
                    <label class="form-label" for="schedWeeklyEnabled">
                        <span><input type="checkbox" id="schedWeeklyEnabled" {'checked' if weekly_enabled else ''} onchange="toggleWeeklyPlan()"> 按每周计划循环预约</span>
                    </label>
                    <div id="weeklyPlanFields" style="display: {'block' if weekly_enabled else 'none'};">
                        <p style="font-size: 13px; color: #475569; line-height: 1.7;">按<strong>入场日期</strong>填写，每天最多设置 3 个时段，系统<strong>从左到右依次尝试预约</strong>。不填写时段表示当天不预约。首选满额或被课程占用时，尝试下一个备选，仅预约您填写的时段。按设定时间执行时，周六入场的场次在周五尝试预约；结果通过已配置的通知渠道发送。</p>
                        <div style="display: grid; grid-template-columns: 48px repeat({MAX_PRIORITY_SLOTS}, minmax(0, 1fr)); gap: 8px; align-items: center;">
                            <span></span><span style="font-size: 12px; color: #64748b;">首选</span><span style="font-size: 12px; color: #64748b;">备选 1</span><span style="font-size: 12px; color: #64748b;">备选 2</span>
                            {weekly_rows_html}
                        </div>
                        <datalist id="weeklyTimeOptions">{weekly_options_html}</datalist>
                        <p style="font-size: 12px; color: #64748b;">时段格式如 16:30-18:00。修改运行中的计划，请先停止，再保存并重新开启。电脑需保持唤醒，服务重启后需重新开启。</p>
                        <div style="margin-top: 12px; font-weight: 600;">指定日期安排（优先于每周计划）</div>
                        <p style="font-size: 12px; color: #64748b; margin: 4px 0 8px;">为指定<strong>入场日期</strong>单独设置预约时段，同一日期优先使用此安排，也可为每周计划外的日期增加预约。最多设置 3 个时段，过期日期会在保存时清理。</p>
                        <div id="overrideRows">{override_rows_html}</div>
                        <button type="button" class="btn-action" onclick="addOverrideRow()" style="font-size: 12px;">➕ 添加日期安排</button>
                    </div>
                </div>

                <!-- 单次定时预约时段 -->
                <div class="form-group" id="singleScheduleFields" style="display: {'none' if weekly_enabled else 'block'};">
                    <div class="form-label">
                        <span>🕒 首选时段</span>
                        <span style="font-size: 12px; font-weight: normal; color: #64748b;">快捷选择或在下方手动修改</span>
                    </div>
                    <div class="time-chips-wrap" id="schedTimeChips">
                        {sched_time_chips_html}
                    </div>
                    <div style="margin-top: 8px;">
                        <input type="text" id="schedPrefTimeInput" class="form-input" placeholder="例如: 19:30-21:00" value="{current_pref_time}">
                    </div>
                </div>

                <!-- 每天开抢触发时刻 (开放自定义，如 07:01:34) -->
                <div class="form-group">
                    <div class="form-label">
                        <span>⏰ 每日准确执行时间（精确到秒）</span>
                        <span style="font-size: 12px; font-weight: normal; color: #64748b;">系统将在设定时间尝试提交，也可使用右侧随机预估按钮</span>
                    </div>
                    <div style="display: flex; gap: 8px; align-items: center; flex-wrap: wrap;">
                        <input type="text" id="schedTargetTimeInput" class="form-input" style="max-width: 170px; font-family: monospace; font-size: 14px; font-weight: 600;" placeholder="07:00:00" value="{_html(current_target_time)}">
                        <div style="display: flex; gap: 6px;">
                            <button type="button" class="btn-action" style="font-size: 12px; padding: 6px 10px;" onclick="setRandomTargetTime()">随机预估（07:01–07:02）</button>
                        </div>
                    </div>
                    <p style="font-size: 12px; color: #64748b; margin-top: 5px; margin-bottom: 0;">支持格式为 <code>HH:MM:SS</code>（如 <code>07:01:34</code>）。这里是准确执行时间；点击随机预估按钮会把 07:01–07:02 之间的随机时刻填入输入框。</p>
                </div>
                <input type="hidden" id="schedTargetDateOffset" value="{_html(target_config.get('target_date_offset', 1))}">

                <!-- 表单项 3: 辅助选项 -->
                <div style="padding: 12px; background: #f8fafc; border-radius: 8px; border: 1px solid #e2e8f0; margin-top: 6px;">
                    <label style="display: flex; align-items: center; gap: 8px; font-size: 13px; color: #334155; cursor: pointer;">
                        <input type="checkbox" id="schedFallbackNearest" checked style="cursor: pointer;">
                        <span>首选时段已满时，允许尝试相邻时段，实际预约时间可能变化；每周计划仅尝试填写的时段</span>
                    </label>
                </div>
            </div>

            <div class="modal-footer">
                <div style="display: flex; gap: 8px;">
                    <button type="button" class="btn-action" id="btnStopScheduler" onclick="stopSchedulerTask()" style="display: {'inline-block' if is_sched_running else 'none'}; background: #fee2e2; border-color: #fca5a5; color: #b91c1c; font-weight: 600;">
                        ⏹️ 停止定时任务
                    </button>
                    <button type="button" class="btn-action" onclick="saveSchedulerConfigOnly()" style="font-weight: 500;">
                        💾 仅保存设置
                    </button>
                </div>
                <div style="display: flex; gap: 8px;">
                    <button type="button" class="btn-action" onclick="closeSchedulerModal()">关闭</button>
                    <button type="button" class="btn-action btn-primary" id="btnStartScheduler" onclick="startSchedulerTask()" style="font-weight: 700; padding: 8px 18px;">
                        {'请先停止再修改计划' if is_sched_running else '🚀 开启定时预约'}
                    </button>
                </div>
            </div>
        </div>
    </div>

    <!-- 余量监测设置与运行状态模态框 -->
    <div id="snipeModal" class="modal-overlay" style="display: none;">
        <div class="modal-card">
            <div class="modal-header">
                <div style="display: flex; align-items: center; gap: 10px;">
                    <span style="font-size: 24px;">🎯</span>
                    <div>
                        <h2 style="font-size: 17px; font-weight: 700; color: #0f172a; margin: 0;">余量监测</h2>
                        <p style="font-size: 12px; color: #64748b; margin: 3px 0 0 0;">按设定间隔检查空余名额，发现名额后自动尝试预约</p>
                    </div>
                </div>
                <button type="button" class="modal-close-btn" onclick="closeSnipeModal()" title="关闭">✕</button>
            </div>

            <div class="modal-body">
                <!-- 工作说明横幅 -->
                <div class="rule-banner">
                    <div style="font-weight: 700; color: #1e3a8a; margin-bottom: 5px; display: flex; align-items: center; gap: 6px;">
                        <span>💡</span>
                        <span>工作说明</span>
                    </div>
                    <div style="color: #1e40af; font-size: 13px; line-height: 1.6;">
                        系统按设定间隔<strong>检查所选场次的空余名额</strong>。<br>
                        若出现空余名额，将<strong>自动尝试提交预约</strong>，结果以场馆系统确认为准。
                    </div>
                </div>

                <!-- 当前余量监测状态卡片 (正在余量监测时高亮展示) -->
                <div id="snipeInfoCard" style="display: {'block' if is_snipe_running else 'none'}; background: #eff6ff; border: 1.5px solid #93c5fd; border-radius: 12px; padding: 14px 16px; margin-bottom: 16px;">
                    <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 10px;">
                        <div style="display: flex; align-items: center; gap: 8px;">
                            <span class="pulse-dot" style="background: #2563eb;"></span>
                            <span style="font-weight: 700; font-size: 14px; color: #1d4ed8;">🟢 正在检查空余名额</span>
                        </div>
                        <span id="snipeInfoPollCount" style="font-size: 12px; color: #1d4ed8; font-weight: 600; background: #dbeafe; padding: 2px 8px; border-radius: 10px;">已检查 {snipe_status.get('poll_count', 0)} 次</span>
                    </div>
                    <div style="display: grid; grid-template-columns: 1fr 1fr; gap: 8px; font-size: 13px; color: #1e293b;">
                        <div><strong>📍 目标场馆:</strong> <span id="snipeInfoStadium">{_html(snipe_status.get('stadium_name') or stadium_name)}</span></div>
                        <div><strong>📅 目标日期:</strong> <span id="snipeInfoDate">{_html(snipe_status.get('target_date') or tomorrow_str)}</span></div>
                        <div><strong>🕒 目标时段:</strong> <span id="snipeInfoTime">{_html(snipe_status.get('preferred_time') or current_pref_time)}</span></div>
                        <div><strong>⚡ 运行模式:</strong> <span>定期检查并尝试预约</span></div>
                    </div>
                    <div id="snipeInfoStatusDesc" style="font-size: 12px; color: #1d4ed8; margin-top: 10px; padding-top: 8px; border-top: 1px dashed #bfdbfe;">
                        {_html(snipe_status.get('status_text', '正在检查所选场次的空余名额...'))}
                    </div>
                </div>

                <!-- 余量监测表单 1: 目标日期 -->
                <div class="form-group">
                    <div class="form-label">
                        <span>📅 入场日期</span>
                        <span style="font-size: 12px; font-weight: normal; color: #64748b;">快捷选择</span>
                    </div>
                    <div class="time-chips-wrap" id="snipeDateChips">
                        <button type="button" class="time-chip" data-val="{today_str}" onclick="setSnipeDate('{today_str}')">今天 ({today_str})</button>
                        <button type="button" class="time-chip active" data-val="{tomorrow_str}" onclick="setSnipeDate('{tomorrow_str}')">明天 ({tomorrow_str})</button>
                    </div>
                    <div style="margin-top: 8px;">
                        <input type="text" id="snipeDateInput" class="form-input" placeholder="输入日期如: {tomorrow_str}" value="{tomorrow_str}">
                    </div>
                </div>

                <!-- 余量监测表单 2: 目标时段 -->
                <div class="form-group">
                    <div class="form-label">
                        <span>🕒 首选时段</span>
                        <span style="font-size: 12px; font-weight: normal; color: #64748b;">快捷选择</span>
                    </div>
                    <div class="time-chips-wrap" id="snipeTimeChips">
                        {snipe_time_chips_html}
                    </div>
                    <div style="margin-top: 8px;">
                        <input type="text" id="snipePrefTimeInput" class="form-input" placeholder="例如: 19:30-21:00" value="{current_pref_time}">
                    </div>
                </div>

                <!-- 余量监测表单 3: 轮询频率选择 -->
                <div class="form-group">
                    <div class="form-label">
                        <span>⏱️ 检查间隔</span>
                        <span style="font-size: 12px; font-weight: normal; color: #64748b;">当前选中: <strong id="snipeIntervalDisplay" style="color: #2563eb; font-weight: 700;">{SNIPE_DEFAULT_POLL_INTERVAL} 秒</strong></span>
                    </div>
                    <div class="time-chips-wrap" id="snipeIntervalChips">
                        {snipe_interval_chips}
                    </div>
                    <input type="hidden" id="snipePollInterval" value="{SNIPE_DEFAULT_POLL_INTERVAL}">
                </div>

                <!-- 余量监测表单 4: 辅助选项 -->
                <div style="padding: 12px; background: #f8fafc; border-radius: 8px; border: 1px solid #e2e8f0; margin-top: 6px;">
                    <label style="display: flex; align-items: center; gap: 8px; font-size: 13px; color: #334155; cursor: pointer;">
                        <input type="checkbox" id="snipeFallbackNearest" checked style="cursor: pointer;">
                        <span>首选时段暂无名额时，允许尝试相邻时段，实际预约时间可能变化</span>
                    </label>
                </div>
            </div>

            <div class="modal-footer">
                <div>
                    <button type="button" class="btn-action" id="btnStopSnipe" onclick="stopSnipeTask()" style="display: {'inline-block' if is_snipe_running else 'none'}; background: #fee2e2; border-color: #fca5a5; color: #b91c1c; font-weight: 600;">
                        ⏹️ 停止余量监测
                    </button>
                </div>
                <div style="display: flex; gap: 8px;">
                    <button type="button" class="btn-action" onclick="closeSnipeModal()">关闭</button>
                    <button type="button" class="btn-action btn-primary" id="btnStartSnipe" onclick="startSnipeTask()" style="font-weight: 700; padding: 8px 18px;" {'disabled' if is_snipe_running else ''}>
                        {'🟢 余量监测中' if is_snipe_running else '🚀 启动余量监测'}
                    </button>
                </div>
            </div>
        </div>
    </div>

    <script>
        function showToast(msg, isSuccess = true) {{
            const t = document.getElementById("toast");
            t.innerText = msg;
            t.style.background = isSuccess ? "#065f46" : "#991b1b";
            t.style.display = "block";
            setTimeout(() => {{ t.style.display = "none"; }}, 4000);
        }}

        let _dialogResolve = null;

        function _closeCustomDialog(result) {{
            const modal = document.getElementById("customDialogModal");
            if (modal) modal.style.display = "none";
            const confirmBtn = document.getElementById("customDialogConfirmBtn");
            const cancelBtn = document.getElementById("customDialogCancelBtn");
            if (confirmBtn) {{
                confirmBtn.disabled = false;
                confirmBtn.onclick = null;
            }}
            if (cancelBtn) {{
                cancelBtn.disabled = false;
                cancelBtn.onclick = null;
            }}
            if (_dialogResolve) {{
                const cb = _dialogResolve;
                _dialogResolve = null;
                cb(result);
            }}
        }}

        function customAlert(message, type = "info", title = "") {{
            return new Promise((resolve) => {{
                const modal = document.getElementById("customDialogModal");
                const iconEl = document.getElementById("customDialogIcon");
                const titleEl = document.getElementById("customDialogTitle");
                const contentEl = document.getElementById("customDialogContent");
                const inputWrap = document.getElementById("customDialogInputWrap");
                const cancelBtn = document.getElementById("customDialogCancelBtn");
                const confirmBtn = document.getElementById("customDialogConfirmBtn");

                if (!modal) {{
                    showToast(message, type === "success" || type === "info");
                    resolve(true);
                    return;
                }}

                if (_dialogResolve) {{
                    const oldResolve = _dialogResolve;
                    _dialogResolve = null;
                    oldResolve(false);
                }}

                _dialogResolve = resolve;

                const icons = {{
                    success: "🎉",
                    error: "❌",
                    warning: "⚠️",
                    info: "💡"
                }};
                const titles = {{
                    success: "操作成功",
                    error: "操作失败",
                    warning: "提醒",
                    info: "系统提示"
                }};

                iconEl.className = "custom-dialog-icon " + type;
                iconEl.innerText = icons[type] || "💡";
                titleEl.innerText = title || titles[type] || "系统提示";
                contentEl.innerText = message;
                if (inputWrap) inputWrap.style.display = "none";
                if (cancelBtn) {{
                    cancelBtn.style.display = "none";
                    cancelBtn.disabled = false;
                }}
                if (confirmBtn) {{
                    confirmBtn.style.display = "inline-block";
                    confirmBtn.disabled = false;
                    confirmBtn.innerText = "我知道了";
                    confirmBtn.className = "dialog-btn dialog-btn-confirm" + (type === "error" ? " danger" : (type === "success" ? " success" : ""));
                    confirmBtn.onclick = () => _closeCustomDialog(true);
                    confirmBtn.focus();
                }}

                modal.style.display = "flex";
            }});
        }}

        function customConfirm(message, title = "请确认操作", options = {{}}) {{
            return new Promise((resolve) => {{
                const modal = document.getElementById("customDialogModal");
                const iconEl = document.getElementById("customDialogIcon");
                const titleEl = document.getElementById("customDialogTitle");
                const contentEl = document.getElementById("customDialogContent");
                const inputWrap = document.getElementById("customDialogInputWrap");
                const cancelBtn = document.getElementById("customDialogCancelBtn");
                const confirmBtn = document.getElementById("customDialogConfirmBtn");

                if (!modal) {{
                    resolve(false);
                    return;
                }}

                if (_dialogResolve) {{
                    const oldResolve = _dialogResolve;
                    _dialogResolve = null;
                    oldResolve(false);
                }}

                _dialogResolve = resolve;

                const isDanger = !!options.isDanger;
                const confirmText = options.confirmText || "确认";
                const cancelText = options.cancelText || "取消";
                const icon = options.icon || (isDanger ? "⚠️" : "❓");
                const iconClass = isDanger ? "warning" : "info";

                iconEl.className = "custom-dialog-icon " + iconClass;
                iconEl.innerText = icon;
                titleEl.innerText = title;
                contentEl.innerText = message;
                if (inputWrap) inputWrap.style.display = "none";

                if (cancelBtn) {{
                    cancelBtn.style.display = "inline-block";
                    cancelBtn.disabled = false;
                    cancelBtn.innerText = cancelText;
                    cancelBtn.onclick = () => _closeCustomDialog(false);
                }}
                if (confirmBtn) {{
                    confirmBtn.style.display = "inline-block";
                    confirmBtn.disabled = false;
                    confirmBtn.innerText = confirmText;
                    confirmBtn.className = "dialog-btn dialog-btn-confirm" + (isDanger ? " danger" : "");
                    confirmBtn.onclick = () => _closeCustomDialog(true);
                    confirmBtn.focus();
                }}

                modal.style.display = "flex";
            }});
        }}

        function customPrompt(message, defaultValue = "", title = "请输入") {{
            return new Promise((resolve) => {{
                const modal = document.getElementById("customDialogModal");
                const iconEl = document.getElementById("customDialogIcon");
                const titleEl = document.getElementById("customDialogTitle");
                const contentEl = document.getElementById("customDialogContent");
                const inputWrap = document.getElementById("customDialogInputWrap");
                const inputEl = document.getElementById("customDialogInput");
                const cancelBtn = document.getElementById("customDialogCancelBtn");
                const confirmBtn = document.getElementById("customDialogConfirmBtn");

                if (!modal) {{
                    resolve(null);
                    return;
                }}

                if (_dialogResolve) {{
                    const oldResolve = _dialogResolve;
                    _dialogResolve = null;
                    oldResolve(null);
                }}

                _dialogResolve = resolve;

                iconEl.className = "custom-dialog-icon info";
                iconEl.innerText = "✏️";
                titleEl.innerText = title;
                contentEl.innerText = message;

                if (inputWrap && inputEl) {{
                    inputWrap.style.display = "block";
                    inputEl.value = defaultValue;
                    inputEl.onkeydown = (e) => {{
                        if (e.key === "Enter") {{
                            e.preventDefault();
                            _closeCustomDialog(inputEl.value.trim());
                        }} else if (e.key === "Escape") {{
                            e.preventDefault();
                            _closeCustomDialog(null);
                        }}
                    }};
                    setTimeout(() => {{
                        inputEl.focus();
                        inputEl.select();
                    }}, 100);
                }}

                if (cancelBtn) {{
                    cancelBtn.style.display = "inline-block";
                    cancelBtn.disabled = false;
                    cancelBtn.innerText = "取消";
                    cancelBtn.onclick = () => _closeCustomDialog(null);
                }}
                if (confirmBtn) {{
                    confirmBtn.style.display = "inline-block";
                    confirmBtn.disabled = false;
                    confirmBtn.innerText = "提交";
                    confirmBtn.className = "dialog-btn dialog-btn-confirm";
                    confirmBtn.onclick = () => {{
                        const val = inputEl ? inputEl.value.trim() : "";
                        _closeCustomDialog(val);
                    }};
                }}

                modal.style.display = "flex";
            }});
        }}

        // 嵌入式二维码自动初始化与状态轮询
        let inlinePollTimer = null;
        async function initInlineQr() {{
            const qrImg = document.getElementById("inlineQrImg");
            const qrStatus = document.getElementById("inlineQrStatus");
            const refBtn = document.getElementById("inlineRefreshBtn");
            if (!qrImg) return;

            if (refBtn) refBtn.style.display = "none";
            if (qrStatus) qrStatus.innerText = "正在获取企业微信登录二维码...";

            try {{
                const res = await fetch("/api/qr", {{
                    method: "POST",
                    headers: {{"Content-Type": "application/json"}}
                }});
                const data = await res.json();
                if (data.success) {{
                    qrImg.src = data.qr_image;
                    if (qrStatus) qrStatus.innerText = "请使用手机企业微信扫一扫";
                    startInlinePolling();
                }} else {{
                    if (qrStatus) qrStatus.innerText = "获取失败: " + (data.error || data.info || "网络异常");
                    if (refBtn) refBtn.style.display = "inline-block";
                }}
            }} catch (err) {{
                if (qrStatus) qrStatus.innerText = "连接失败，请检查网络后重试";
                if (refBtn) refBtn.style.display = "inline-block";
            }}
        }}

        function startInlinePolling() {{
            if (inlinePollTimer) clearInterval(inlinePollTimer);
            inlinePollTimer = setInterval(async () => {{
                const qrStatus = document.getElementById("inlineQrStatus");
                const refBtn = document.getElementById("inlineRefreshBtn");
                try {{
                    const res = await fetch("/api/qr_status", {{
                        method: "POST",
                        headers: {{"Content-Type": "application/json"}}
                    }});
                    const data = await res.json();
                    if (data.code === "0") {{
                        if (qrStatus) qrStatus.innerText = "等待手机企业微信扫码...";
                    }} else if (data.code === "2") {{
                        if (qrStatus) qrStatus.innerText = "已扫码！请在手机端点击【确认登录】...";
                    }} else if (data.code === "1" || data.logged_in) {{
                        clearInterval(inlinePollTimer);
                        if (qrStatus) qrStatus.innerText = "🎉 登录成功！正在加载场地...";
                        showToast("🎉 登录成功！正在加载场地...", true);
                        setTimeout(() => location.reload(), 900);
                    }} else if (data.code === "3") {{
                        clearInterval(inlinePollTimer);
                        if (qrStatus) qrStatus.innerText = "二维码已失效，请刷新";
                        if (refBtn) refBtn.style.display = "inline-block";
                    }} else if (data.code === "error") {{
                        clearInterval(inlinePollTimer);
                        if (qrStatus) qrStatus.innerText = data.desc || "登录未完成，请刷新二维码后重试";
                        if (refBtn) refBtn.style.display = "inline-block";
                    }}
                }} catch(e) {{}}
            }}, 1200);
        }}

        async function inlinePwLogin(ev) {{
            ev.preventDefault();
            const btn = document.getElementById("inlinePwBtn");
            const msg = document.getElementById("inlinePwMsg");
            const usernameInput = document.getElementById("inlinePwUser");
            const passwordInput = document.getElementById("inlinePwPass");
            const rememberInput = document.getElementById("inlinePwRemember");

            const username = usernameInput ? usernameInput.value.trim() : "";
            const password = passwordInput ? passwordInput.value : "";
            const remember = rememberInput ? rememberInput.checked : true;

            if (!username || !password) {{
                if (msg) {{
                    msg.style.color = "#b91c1c";
                    msg.innerText = "请填写账号和密码";
                }}
                return false;
            }}

            if (btn) {{
                btn.disabled = true;
                btn.innerText = "⏳ 正在登录...";
            }}
            if (msg) {{
                msg.style.color = "#475569";
                msg.innerText = "正在登录，请稍候...";
            }}

            try {{
                const res = await fetch("/api/pw_login", {{
                    method: "POST",
                    headers: {{"Content-Type": "application/json"}},
                    body: JSON.stringify({{
                        username: username,
                        password: password,
                        remember: remember
                    }})
                }});
                const data = await res.json();
                if (data.success) {{
                    if (inlinePollTimer) clearInterval(inlinePollTimer);
                    if (msg) {{
                        msg.style.color = "#16a34a";
                        msg.innerText = "🎉 登录成功！正在加载场地与预约数据...";
                    }}
                    showToast("🎉 登录成功！正在加载场地...", true);
                    setTimeout(() => location.reload(), 900);
                }} else {{
                    if (msg) {{
                        msg.style.color = "#b91c1c";
                        msg.innerText = data.error || data.info || "登录失败，请检查账号、密码或网络";
                    }}
                }}
            }} catch (e) {{
                if (msg) {{
                    msg.style.color = "#b91c1c";
                    msg.innerText = "连接失败，请检查网络后重试";
                }}
            }} finally {{
                if (btn) {{
                    btn.disabled = false;
                    btn.innerText = "🔑 账号密码登录";
                }}
            }}
            return false;
        }}

        const IS_SESSION_VALID = {"true" if is_session_valid else "false"};
        let autoRefreshInterval = null;
        function toggleAutoRefresh(enable, showNotify = true) {{
            if (!IS_SESSION_VALID) {{
                if (autoRefreshInterval) {{
                    clearInterval(autoRefreshInterval);
                    autoRefreshInterval = null;
                }}
                const chk = document.getElementById("autoRefreshToggle");
                if (chk) chk.checked = false;
                return;
            }}

            try {{
                localStorage.setItem("xdty_auto_refresh", enable ? "1" : "0");
            }} catch(e) {{}}

            if (autoRefreshInterval) {{
                clearInterval(autoRefreshInterval);
                autoRefreshInterval = null;
            }}
            const chk = document.getElementById("autoRefreshToggle");
            if (chk) chk.checked = enable;

            if (enable) {{
                autoRefreshInterval = setInterval(() => {{
                    location.reload();
                }}, 30000);
                if (showNotify) showToast("已开启每 30 秒刷新场次余量并检查登录状态", true);
            }} else {{
                if (showNotify) showToast("已关闭自动刷新", true);
            }}
        }}

        window.addEventListener("DOMContentLoaded", () => {{
            if (IS_SESSION_VALID) {{
                try {{
                    const saved = localStorage.getItem("xdty_auto_refresh");
                    if (saved === "1") {{
                        toggleAutoRefresh(true, false);
                    }}
                }} catch(e) {{}}
            }} else {{
                // 未登录状态下清除定时器，确保不会每隔 30 秒重复检测
                if (autoRefreshInterval) {{
                    clearInterval(autoRefreshInterval);
                    autoRefreshInterval = null;
                }}
            }}

            if (document.getElementById("inlineQrImg")) {{
                initInlineQr();
            }}

            fetchSchedulerStatus();
            fetchSnipeStatus();
            fetchNotifyConfig();
            fetchMyOrders();
        }});

        let _wechatPoll = null;
        let _wechatStatusPending = false;

        function openNotifyModal() {{
            const modal = document.getElementById("notifyModal");
            if (modal) modal.style.display = "flex";
            fetchNotifyConfig();
            fetchWechatStatus();
            if (_wechatPoll) clearInterval(_wechatPoll);
            _wechatPoll = setInterval(fetchWechatStatus, 2000);
        }}

        function closeNotifyModal() {{
            if (_wechatPoll) clearInterval(_wechatPoll);
            _wechatPoll = null;
            const modal = document.getElementById("notifyModal");
            if (modal) modal.style.display = "none";
        }}

        async function fetchNotifyConfig() {{
            try {{
                const res = await fetch("/api/notify/config");
                const data = await res.json();
                if (data.status === "ok") {{
                    updateNotifyUIState(!!data.enabled, data.email || "", !!data.wechat_enabled);
                }}
            }} catch (err) {{
                console.error("获取通知配置异常:", err);
            }}
        }}

        function updateNotifyUIState(enabled, email = null, wechatEnabled = null) {{
            if (wechatEnabled !== null) document.getElementById("notifyWechatSwitch").checked = wechatEnabled;
            const sw = document.getElementById("notifySwitch");
            if (sw) sw.checked = enabled;

            if (email !== null) {{
                const inp = document.getElementById("notifyEmailInput");
                if (inp && !inp.matches(':focus')) {{
                    inp.value = email;
                }}
            }}

            const topDot = document.getElementById("topNotifyDot");
            if (topDot) {{
                topDot.style.background = enabled ? "#10b981" : "#94a3b8";
            }}

            const featBadge = document.getElementById("featureNotifyStatusBadge");
            if (featBadge) {{
                if (enabled) {{
                    featBadge.style.background = "#dcfce7";
                    featBadge.style.color = "#15803d";
                    featBadge.innerText = "🟢 已开启";
                }} else {{
                    featBadge.style.background = "#f1f5f9";
                    featBadge.style.color = "#64748b";
                    featBadge.innerText = "⚪ 未开启";
                }}
            }}
        }}

        async function sendTestNotification() {{
            const emailInp = document.getElementById("notifyEmailInput");
            const email = emailInp ? emailInp.value.trim() : "";
            const wechatEnabled = document.getElementById("notifyWechatSwitch").checked;
            if (!email && !wechatEnabled) {{
                await customAlert("请填写邮箱或开启并绑定微信 bot 后再测试。", "warning");
                if (emailInp) emailInp.focus();
                return;
            }}

            if (email && !/^[^\\s@]+@[^\\s@]+\\.[^\\s@]+$/.test(email)) {{
                await customAlert("邮箱格式不正确，请填写标准邮箱（例如: 123456@qq.com）！", "warning");
                if (emailInp) emailInp.focus();
                return;
            }}

            const btn = document.getElementById("btnTestNotify");
            const originalText = btn ? btn.innerHTML : "🧪 发送测试通知";
            if (btn) {{
                btn.disabled = true;
                btn.innerHTML = "⏳ 正在发送中...";
            }}

            try {{
                const res = await fetch("/api/notify/test", {{
                    method: "POST",
                    headers: {{ "Content-Type": "application/json" }},
                    body: JSON.stringify({{ email: email, wechat_enabled: wechatEnabled }})
                }});
                const data = await res.json();
                if (data.status === "ok" || data.status === "partial") {{
                    await customAlert(data.info, data.status === "ok" ? "success" : "warning", "通知测试结果");
                }} else {{
                    await customAlert(`测试通知发送失败：\\n${{data.message || '未知错误'}}`, "error", "发送测试失败");
                }}
            }} catch (err) {{
                await customAlert("连接失败，请检查网络后重试", "error");
            }} finally {{
                if (btn) {{
                    btn.disabled = false;
                    btn.innerHTML = originalText;
                }}
            }}
        }}

        async function saveNotificationSettings() {{
            const sw = document.getElementById("notifySwitch");
            const emailInp = document.getElementById("notifyEmailInput");
            const enabled = sw ? sw.checked : false;
            const email = emailInp ? emailInp.value.trim() : "";

            const wechatEnabled = document.getElementById("notifyWechatSwitch").checked;
            if (enabled && !email && !wechatEnabled) {{
                await customAlert("请填写邮箱或开启微信 bot 通知。", "warning");
                if (emailInp) emailInp.focus();
                return;
            }}

            if (email && !/^[^\\s@]+@[^\\s@]+\\.[^\\s@]+$/.test(email)) {{
                await customAlert("邮箱格式不正确，请填写标准邮箱（例如: 123456@qq.com）！", "warning");
                if (emailInp) emailInp.focus();
                return;
            }}

            const btn = document.getElementById("btnSaveNotify");
            if (btn) {{
                btn.disabled = true;
                btn.innerText = "正在保存...";
            }}

            try {{
                const res = await fetch("/api/notify/config", {{
                    method: "POST",
                    headers: {{ "Content-Type": "application/json" }},
                    body: JSON.stringify({{ enabled: enabled, email: email, wechat_enabled: wechatEnabled }})
                }});
                const data = await res.json();
                if (data.status === "ok") {{
                    updateNotifyUIState(enabled, email);
                    showToast("✅ 通知配置已成功保存！");
                    closeNotifyModal();
                }} else {{
                    await customAlert(`保存通知配置失败：${{data.message || '未知错误'}}`, "error");
                }}
            }} catch (err) {{
                await customAlert("连接失败，请检查网络后重试", "error");
            }} finally {{
                if (btn) {{
                    btn.disabled = false;
                    btn.innerText = "保存设置";
                }}
            }}
        }}

        async function fetchWechatStatus() {{
            if (_wechatStatusPending) return;
            _wechatStatusPending = true;
            try {{
                const res = await fetch("/api/notify/wechat/status");
                const data = await res.json();
                renderWechatStatus(data);
            }} catch (err) {{
                document.getElementById("wechatNotifyStatus").textContent = "微信状态加载失败，请稍后重试";
            }} finally {{ _wechatStatusPending = false; }}
        }}

        function renderWechatStatus(data) {{
            document.getElementById("wechatNotifyStatus").textContent = data.info || "尚未连接微信 bot";
            const qr = document.getElementById("wechatNotifyQr");
            const image = data.qr_image || "";
            if (image.startsWith("data:image/png;base64,")) {{
                if (qr.getAttribute("src") !== image) qr.src = image;
                qr.style.display = "block";
            }} else {{ qr.style.display = "none"; qr.removeAttribute("src"); }}
            document.getElementById("wechatVerifyBox").style.display = data.phase === "need_verifycode" ? "block" : "none";
        }}

        async function wechatAction(action) {{
            const buttons = document.querySelectorAll("#notifyModal button");
            buttons.forEach(button => button.disabled = true);
            try {{
                const body = action === "verify" ? {{ code: document.getElementById("wechatVerifyCode").value.trim() }} : {{}};
                const res = await fetch("/api/notify/wechat/" + action, {{
                    method: "POST", headers: {{ "Content-Type": "application/json" }}, body: JSON.stringify(body)
                }});
                const data = await res.json();
                if (!data.success) {{ await customAlert(data.info || "微信连接操作失败", "warning"); return; }}
                if (action === "verify") document.getElementById("wechatVerifyCode").value = "";
                renderWechatStatus(data);
            }} catch (err) {{ await customAlert("微信连接操作失败，请稍后重试", "error"); }}
            finally {{ buttons.forEach(button => button.disabled = false); }}
        }}

        let _allMyOrders = [];
        let _currentOrderFilter = 'active';

        function openMyOrdersModal() {{
            const modal = document.getElementById("myOrdersModal");
            if (modal) modal.style.display = "flex";
            fetchMyOrders();
        }}

        function closeMyOrdersModal() {{
            const modal = document.getElementById("myOrdersModal");
            if (modal) modal.style.display = "none";
        }}

        function filterMyOrders(filterType) {{
            _currentOrderFilter = filterType;
            const tabActive = document.getElementById("tabOrderActive");
            const tabAll = document.getElementById("tabOrderAll");
            if (tabActive) {{
                if (filterType === 'active') tabActive.classList.add("active");
                else tabActive.classList.remove("active");
            }}
            if (tabAll) {{
                if (filterType === 'all') tabAll.classList.add("active");
                else tabAll.classList.remove("active");
            }}
            renderOrdersList();
        }}

        async function fetchMyOrders(isManualRefresh = false) {{
            const loadingEl = document.getElementById("myOrdersLoading");
            const listEl = document.getElementById("myOrdersList");
            const emptyEl = document.getElementById("myOrdersEmpty");
            const refreshBtn = document.getElementById("btnRefreshOrders");

            if (refreshBtn) {{
                refreshBtn.disabled = true;
                refreshBtn.innerHTML = "<span>⏳ 刷新中...</span>";
            }}

            if (loadingEl) loadingEl.style.display = "block";
            if (listEl) listEl.style.display = "none";
            if (emptyEl) emptyEl.style.display = "none";

            try {{
                const res = await fetch("/api/orders/my");
                const data = await res.json();
                if (loadingEl) loadingEl.style.display = "none";

                if (data.success) {{
                    _allMyOrders = Array.isArray(data.orders) ? data.orders : [];
                    const activeOrders = _allMyOrders.filter(o => o.audit_status === 1);
                    const activeCount = activeOrders.length;

                    const badge = document.getElementById("featureMyOrdersBadge");
                    if (badge) {{
                        if (activeCount > 0) {{
                            badge.style.background = "#dcfce7";
                            badge.style.color = "#15803d";
                            badge.innerText = `${{activeCount}} 场有效`;
                        }} else {{
                            badge.style.background = "#eff6ff";
                            badge.style.color = "#2563eb";
                            badge.innerText = "0 场有效";
                        }}
                    }}

                    const countActive = document.getElementById("countOrderActive");
                    const countAll = document.getElementById("countOrderAll");
                    if (countActive) countActive.innerText = activeCount;
                    if (countAll) countAll.innerText = _allMyOrders.length;

                    if (activeCount === 0 && _allMyOrders.length > 0 && _currentOrderFilter === 'active' && !isManualRefresh) {{
                        filterMyOrders('all');
                        return;
                    }}

                    renderOrdersList();
                    if (isManualRefresh) {{
                        showToast("✅ 我的预约记录已刷新！");
                    }}
                }} else {{
                    if (emptyEl) {{
                        emptyEl.style.display = "block";
                        emptyEl.innerHTML = `<div style="font-size: 32px; margin-bottom: 8px;">⚠️</div><div style="font-weight: 600; color: #b91c1c;">${{data.info || '获取预约记录失败'}}</div>`;
                    }}
                }}
            }} catch (err) {{
                if (loadingEl) loadingEl.style.display = "none";
                if (emptyEl) {{
                    emptyEl.style.display = "block";
                    emptyEl.innerHTML = `<div style="font-size: 32px; margin-bottom: 8px;">❌</div><div style="font-weight: 600; color: #b91c1c;">连接失败，请检查网络后重试</div>`;
                }}
            }} finally {{
                if (refreshBtn) {{
                    refreshBtn.disabled = false;
                    refreshBtn.innerHTML = "<span>🔄 刷新列表</span>";
                }}
            }}
        }}

        function renderOrdersList() {{
            const listEl = document.getElementById("myOrdersList");
            const emptyEl = document.getElementById("myOrdersEmpty");
            const summaryEl = document.getElementById("myOrdersSummaryText");
            if (!listEl) return;

            let filtered = [];
            if (_currentOrderFilter === 'active') {{
                filtered = _allMyOrders.filter(o => o.audit_status === 1);
            }} else {{
                filtered = _allMyOrders;
            }}

            if (summaryEl) {{
                summaryEl.innerText = `共显示 ${{filtered.length}} 条记录 (总计 ${{_allMyOrders.length}} 条)`;
            }}

            if (filtered.length === 0) {{
                listEl.style.display = "none";
                if (emptyEl) {{
                    emptyEl.style.display = "block";
                    if (_currentOrderFilter === 'active') {{
                        emptyEl.innerHTML = `
                            <div style="font-size: 36px; margin-bottom: 8px;">📭</div>
                            <div style="font-size: 14px; font-weight: 600; color: #64748b;">暂无有效预约</div>
                            <div style="font-size: 12px; color: #94a3b8; margin-top: 4px;">您可以选择场次立即预约，或设置定时预约。</div>
                        `;
                    }} else {{
                        emptyEl.innerHTML = `
                            <div style="font-size: 36px; margin-bottom: 8px;">📭</div>
                            <div style="font-size: 14px; font-weight: 600; color: #64748b;">暂无任何预约记录</div>
                        `;
                    }}
                }}
                return;
            }}

            if (emptyEl) emptyEl.style.display = "none";
            listEl.style.display = "flex";

            listEl.innerHTML = filtered.map(order => {{
                const isActive = (order.audit_status === 1);
                let statusBadge = "";
                if (order.audit_status === 1) {{
                    statusBadge = `<span style="background: #dcfce7; color: #15803d; font-size: 12px; font-weight: 700; padding: 3px 10px; border-radius: 8px; display: inline-flex; align-items: center; gap: 4px;">🟢 预约成功 (有效)</span>`;
                }} else if (order.audit_status === 2) {{
                    statusBadge = `<span style="background: #f1f5f9; color: #475569; font-size: 12px; font-weight: 600; padding: 3px 10px; border-radius: 8px;">⚪ 已核销</span>`;
                }} else if (order.audit_status === 3) {{
                    statusBadge = `<span style="background: #fee2e2; color: #b91c1c; font-size: 12px; font-weight: 600; padding: 3px 10px; border-radius: 8px;">✕ 已取消</span>`;
                }} else if (order.audit_status === 6) {{
                    statusBadge = `<span style="background: #fef3c7; color: #b45309; font-size: 12px; font-weight: 600; padding: 3px 10px; border-radius: 8px;">⏳ 待支付</span>`;
                }} else {{
                    statusBadge = `<span style="background: #f1f5f9; color: #475569; font-size: 12px; font-weight: 600; padding: 3px 10px; border-radius: 8px;">${{order.audit_status_text || '已完成'}}</span>`;
                }}

                const timeSlotHtml = (order.date && order.interval_time)
                    ? `<div style="background: ${{isActive ? '#f0fdf4' : '#f8fafc'}}; border: 1px solid ${{isActive ? '#bbf7d0' : '#e2e8f0'}}; border-radius: 8px; padding: 10px 12px; margin: 10px 0; display: flex; align-items: center; gap: 8px;">
                           <span style="font-size: 18px;">🕒</span>
                           <div>
                               <div style="font-size: 14px; font-weight: 700; color: ${{isActive ? '#15803d' : '#1e293b'}};">${{order.date}} ${{order.week || ''}} ${{order.interval_time}}</div>
                               <div style="font-size: 12px; color: #64748b; margin-top: 2px;">📍 场地: ${{order.area_name || order.venue_name || order.stadium_name || '主场馆'}}</div>
                           </div>
                       </div>`
                    : `<div style="margin: 8px 0; font-size: 13px; color: #64748b;">
                           <span>📍 校区场地: ${{order.location || ''}} · ${{order.stadium_name || '健身房'}}</span>
                       </div>`;

                const stadiumDisplay = order.stadium_name || '厦大健身房';
                const orderNum = order.order_num || ('ID: ' + order.order_id);

                return `
                    <div class="order-card ${{isActive ? 'active-order' : ''}}">
                        <div style="display: flex; justify-content: space-between; align-items: center;">
                            <div style="font-weight: 700; font-size: 15px; color: #0f172a; display: flex; align-items: center; gap: 6px;">
                                <span>🏋️</span>
                                <span>${{stadiumDisplay}}</span>
                            </div>
                            <div>${{statusBadge}}</div>
                        </div>

                        ${{timeSlotHtml}}

                        <div style="display: flex; justify-content: space-between; align-items: center; font-size: 11px; color: #94a3b8; border-top: 1px dashed #f1f5f9; padding-top: 8px; margin-top: 6px;">
                            <div>订单号: <span style="font-family: monospace; color: #64748b;">${{orderNum}}</span></div>
                            <div>项目: ${{order.project_name || '健身房'}}</div>
                        </div>
                    </div>
                `;
            }}).join("");
        }}

        let currentSchedulerRunning = false;

        function openSchedulerModal() {{
            const modal = document.getElementById("schedulerModal");
            if (modal) modal.style.display = "flex";
            fetchSchedulerStatus();
        }}

        function closeSchedulerModal() {{
            const modal = document.getElementById("schedulerModal");
            if (modal) modal.style.display = "none";
        }}

        function selectVenuePreset(key) {{
            const xianganCard = document.getElementById("cardVenueXiangan");
            const simingCard = document.getElementById("cardVenueSiming");
            const sId = document.getElementById("schedStadiumId");
            const sName = document.getElementById("schedStadiumName");
            const aName = document.getElementById("schedAreaName");
            const vId = document.getElementById("schedVenueId");
            const aId = document.getElementById("schedAreaId");
            const uRange = document.getElementById("schedUserRange");
            const schedWrap = document.getElementById("schedTimeChips");

            const xianganTimes = [
                ["19:30-21:00", "⭐ 19:30-21:00 (晚场)"],
                ["18:00-19:30", "18:00-19:30 (傍晚)"],
                ["16:30-18:00", "16:30-18:00 (下午)"],
                ["15:00-16:30", "15:00-16:30 (下午)"],
                ["13:30-15:00", "13:30-15:00 (午间)"],
                ["12:00-13:30", "12:00-13:30 (午间)"],
                ["10:30-12:00", "10:30-12:00 (上午)"]
            ];
            const simingTimes = [
                ["19:30-21:00", "⭐ 19:30-21:00 (晚场)"],
                ["18:30-19:20", "18:30-19:20 (傍晚)"],
                ["16:40-18:20", "16:40-18:20 (下午)"],
                ["14:30-16:10", "14:30-16:10 (午后)"]
            ];

            if (key === "siming") {{
                if (xianganCard) xianganCard.classList.remove("selected");
                if (simingCard) simingCard.classList.add("selected");
                if (sId) sId.value = "6";
                if (sName) sName.value = "思明校区健身房";
                if (aName) aName.value = "思明校区健身房";
                if (vId) vId.value = "6";
                if (aId) aId.value = "0";
                if (uRange) uRange.value = "[]";
                if (schedWrap) {{
                    const curVal = document.getElementById("schedPrefTimeInput")?.value || "19:30-21:00";
                    schedWrap.innerHTML = simingTimes.map(t => `<button type="button" class="time-chip ${{curVal === t[0] ? 'active' : ''}}" data-val="${{t[0]}}" onclick="setTimeChip('${{t[0]}}')">${{t[1]}}</button>`).join("");
                }}
            }} else {{
                if (simingCard) simingCard.classList.remove("selected");
                if (xianganCard) xianganCard.classList.add("selected");
                if (sId) sId.value = "16";
                if (sName) sName.value = "翔安校区健身房";
                if (aName) aName.value = "爱秋体育馆健身房";
                if (vId) vId.value = "14";
                if (aId) aId.value = "67";
                if (uRange) uRange.value = "[67]";
                if (schedWrap) {{
                    const curVal = document.getElementById("schedPrefTimeInput")?.value || "19:30-21:00";
                    schedWrap.innerHTML = xianganTimes.map(t => `<button type="button" class="time-chip ${{curVal === t[0] ? 'active' : ''}}" data-val="${{t[0]}}" onclick="setTimeChip('${{t[0]}}')">${{t[1]}}</button>`).join("");
                }}
            }}
        }}

        function setTimeChip(val) {{
            const inp = document.getElementById("schedPrefTimeInput");
            if (inp) inp.value = val;
            const chips = document.querySelectorAll("#schedTimeChips .time-chip");
            chips.forEach(btn => {{
                if (btn.getAttribute("data-val") === val) {{
                    btn.classList.add("active");
                }} else {{
                    btn.classList.remove("active");
                }}
            }});
        }}

        function setTargetTime(val) {{
            const el = document.getElementById("schedTargetTimeInput");
            if (el) el.value = val;
        }}

        function setRandomTargetTime() {{
            const start = 7 * 3600 + 60;   // 07:01:00
            const end = 7 * 3600 + 120;    // 07:02:00
            const total = start + Math.floor(Math.random() * (end - start + 1));
            const hh = String(Math.floor(total / 3600)).padStart(2, "0");
            const mm = String(Math.floor((total % 3600) / 60)).padStart(2, "0");
            const ss = String(total % 60).padStart(2, "0");
            setTargetTime(hh + ":" + mm + ":" + ss);
        }}

        async function fetchSchedulerStatus() {{
            try {{
                const res = await fetch("/api/scheduler/status");
                const data = await res.json();
                const isRunning = !!data.running;
                currentSchedulerRunning = isRunning;

                // 1. 同步功能专属栏定时预约按钮与活动状态
                const featBtn = document.getElementById("featureSchedBtn");
                const featActive = document.getElementById("featureSchedActiveBtn");
                if (isRunning) {{
                    if (featBtn) featBtn.style.display = "none";
                    if (featActive) featActive.style.display = "inline-flex";
                }} else {{
                    if (featBtn) featBtn.style.display = "inline-flex";
                    if (featActive) featActive.style.display = "none";
                }}

                // 2. 同步弹窗内的当前预约信息卡片与操作按钮
                const infoCard = document.getElementById("bookingInfoCard");
                const btnStop = document.getElementById("btnStopScheduler");
                const btnStart = document.getElementById("btnStartScheduler");
                const infoStadium = document.getElementById("infoStadiumName");
                const infoPref = document.getElementById("infoPrefTime");
                const infoDesc = document.getElementById("infoStatusDesc");

                if (infoStadium && data.stadium_name) infoStadium.innerText = data.stadium_name;
                if (infoPref && data.preferred_time) infoPref.innerText = data.preferred_time;
                if (infoDesc && data.status_text) infoDesc.innerText = data.status_text;
                const visitEl = document.getElementById("infoVisitDate");
                if (visitEl) visitEl.innerText = data.target_date || "—";
                const runEl = document.getElementById("infoRunAt");
                if (runEl) runEl.innerText = data.next_run_dt || "—";
                if (btnStart) btnStart.disabled = isRunning;

                if (isRunning) {{
                    if (infoCard) infoCard.style.display = "block";
                    if (btnStop) btnStop.style.display = "inline-block";
                    if (btnStart) btnStart.innerText = "请先停止再修改计划";
                }} else {{
                    if (infoCard) infoCard.style.display = "none";
                    if (btnStop) btnStop.style.display = "none";
                    if (btnStart) btnStart.innerText = "🚀 开启定时预约";
                }}
            }} catch(e) {{}}
        }}

        function toggleWeeklyPlan() {{
            const enabled = document.getElementById("schedWeeklyEnabled").checked;
            document.getElementById("weeklyPlanFields").style.display = enabled ? "block" : "none";
            document.getElementById("singleScheduleFields").style.display = enabled ? "none" : "block";
            const fallback = document.getElementById("schedFallbackNearest");
            fallback.disabled = enabled;
            if (enabled) fallback.checked = false;
        }}

        function addOverrideRow() {{
            const row = document.createElement("div");
            row.className = "override-row";
            row.style.cssText = "{override_row_style}";
            row.innerHTML = '<input type="date" class="form-input override-date" aria-label="指定入场日期">'
                + '<input class="form-input override-slot" list="weeklyTimeOptions" aria-label="指定日期首选时段" placeholder="16:30-18:00">'
                + '<input class="form-input override-slot" list="weeklyTimeOptions" aria-label="指定日期第 2 优先级时段" placeholder="备选 1（可选）">'
                + '<input class="form-input override-slot" list="weeklyTimeOptions" aria-label="指定日期第 3 优先级时段" placeholder="备选 2（可选）">'
                + '<button type="button" class="btn-action" title="删除" onclick="this.parentElement.remove()">🗑️</button>';
            document.getElementById("overrideRows").appendChild(row);
        }}

        function getSchedulerPayload() {{
            const sId = parseInt(document.getElementById("schedStadiumId").value || "16");
            const sName = document.getElementById("schedStadiumName").value || "翔安校区健身房";
            const aName = document.getElementById("schedAreaName").value || "爱秋体育馆健身房";
            const vId = parseInt(document.getElementById("schedVenueId").value || (sId === 6 ? "6" : "14"));
            const aId = parseInt(document.getElementById("schedAreaId").value || (sId === 6 ? "0" : "67"));
            const uRange = document.getElementById("schedUserRange").value || (sId === 6 ? "[]" : "[67]");
            const prefTime = (document.getElementById("schedPrefTimeInput").value || "19:30-21:00").trim();
            const targetTime = (document.getElementById("schedTargetTimeInput").value || "07:00:00").trim();
            const dateOffset = parseInt(document.getElementById("schedTargetDateOffset").value || "1");
            const fallbackNearest = document.getElementById("schedFallbackNearest").checked;
            const weeklyEnabled = document.getElementById("schedWeeklyEnabled").checked;
            // 每天最多三个时段，按输入框顺序即优先级从高到低；留空的跳过
            const readSlots = (inputs) => [...inputs].map(i => i.value.trim()).filter(Boolean);
            const weeklyPlan = {{}};
            for (let day = 1; day <= 7; day++) {{
                const slots = readSlots(document.querySelectorAll(`[id^="weeklyDay${{day}}_"]`));
                if (slots.length) weeklyPlan[String(day)] = slots;
            }}
            const dateOverrides = {{}};
            document.querySelectorAll("#overrideRows .override-row").forEach(row => {{
                const d = row.querySelector(".override-date").value.trim();
                const slots = readSlots(row.querySelectorAll(".override-slot"));
                if (d && slots.length) dateOverrides[d] = slots;
            }});

            return {{
                target: {{
                    stadium_id: sId,
                    stadium_name: sName,
                    area_name: aName,
                    venue_id: vId,
                    area_id: aId,
                    user_range: uRange,
                    preferred_time: prefTime,
                    target_date_offset: dateOffset
                }},
                scheduler: {{
                    target_time: targetTime,
                    fallback_nearest: fallbackNearest,
                    weekly_enabled: weeklyEnabled,
                    weekly_plan: weeklyPlan,
                    date_overrides: dateOverrides
                }}
            }};
        }}

        async function saveSchedulerConfigOnly() {{
            const payload = getSchedulerPayload();
            showToast("⏳ 正在保存配置...", true);
            try {{
                const res = await fetch("/api/scheduler/config", {{
                    method: "POST",
                    headers: {{"Content-Type": "application/json"}},
                    body: JSON.stringify(payload)
                }});
                const data = await res.json();
                if (data.success) {{
                    showToast("🎉 设置已保存，正在刷新场次数据...", true);
                    setTimeout(() => location.reload(), 800);
                }} else {{
                    await customAlert(data.info || "未知错误", "error", "保存配置失败");
                }}
            }} catch(e) {{
                await customAlert("设置保存失败，请检查网络后重试", "error");
            }}
        }}

        async function startSchedulerTask() {{
            const payload = getSchedulerPayload();
            showToast("⏳ 正在开启定时预约任务...", true);
            const btnStart = document.getElementById("btnStartScheduler");
            if (btnStart) {{
                btnStart.disabled = true;
                btnStart.innerText = "⏳ 正在开启...";
            }}
            try {{
                const res = await fetch("/api/scheduler/start", {{
                    method: "POST",
                    headers: {{"Content-Type": "application/json"}},
                    body: JSON.stringify(payload)
                }});
                const data = await res.json();
                if (data.success) {{
                    showToast(data.info || "定时预约已开启，请查看下次执行时间", true);
                    fetchSchedulerStatus();
                    setTimeout(() => location.reload(), 1000);
                }} else {{
                    if (btnStart) {{
                        btnStart.disabled = false;
                        btnStart.innerText = "🚀 开启定时预约";
                    }}
                    await customAlert(data.info || "未知错误", "error", "开启定时预约失败");
                }}
            }} catch(e) {{
                if (btnStart) {{
                    btnStart.disabled = false;
                    btnStart.innerText = "🚀 开启定时预约";
                }}
                await customAlert("定时任务启动失败，请检查网络后重试", "error");
            }}
        }}

        async function stopSchedulerTask() {{
            if (!await customConfirm("确认停止定时任务吗？已成功的预约仍然有效，正在提交的请求请在预约记录中核对结果。", "停止定时任务", {{ isDanger: true, confirmText: "停止任务" }})) return;
            showToast("⏳ 正在停止定时任务...", true);
            const btnStop = document.getElementById("btnStopScheduler");
            if (btnStop) {{
                btnStop.disabled = true;
                btnStop.innerText = "⏳ 正在停止...";
            }}
            try {{
                const res = await fetch("/api/scheduler/stop", {{
                    method: "POST",
                    headers: {{"Content-Type": "application/json"}}
                }});
                const data = await res.json();
                if (data.success) {{
                    showToast(data.info || "定时任务已停止", true);
                    fetchSchedulerStatus();
                    setTimeout(() => location.reload(), 800);
                }} else {{
                    if (btnStop) {{
                        btnStop.disabled = false;
                        btnStop.innerText = "⏹️ 停止定时任务";
                    }}
                    await customAlert(data.info || "未知错误", "error", "停止失败");
                }}
            }} catch(e) {{
                if (btnStop) {{
                    btnStop.disabled = false;
                    btnStop.innerText = "⏹️ 停止定时任务";
                }}
                await customAlert("停止任务请求失败，请检查任务状态后重试", "error");
            }}
        }}

        async function switchCampus(campus) {{
            const campusName = (campus === "siming" ? "思明校区" : "翔安校区");
            showToast(`⏳ 正在切换至 ${{campusName}} 并加载最新场次...`, true);
            try {{
                const res = await fetch("/api/campus/switch", {{
                    method: "POST",
                    headers: {{"Content-Type": "application/json"}},
                    body: JSON.stringify({{ campus: campus }})
                }});
                const data = await res.json();
                if (data.success) {{
                    showToast(`🎉 ${{data.info || "切换成功"}}`, true);
                    setTimeout(() => {{
                        window.location.reload();
                    }}, 350);
                }} else {{
                    await customAlert("切换校区失败: " + (data.info || "未知错误"), "error");
                }}
            }} catch(e) {{
                await customAlert("切换校区失败，请检查网络后重试", "error");
            }}
        }}

        let currentSnipeRunning = false;
        let snipePollStatusTimer = null;

        function openSnipeModal() {{
            const modal = document.getElementById("snipeModal");
            if (modal) modal.style.display = "flex";
            fetchSnipeStatus();
            if (snipePollStatusTimer) clearInterval(snipePollStatusTimer);
            snipePollStatusTimer = setInterval(fetchSnipeStatus, 1500);
        }}

        function closeSnipeModal() {{
            const modal = document.getElementById("snipeModal");
            if (modal) modal.style.display = "none";
            if (snipePollStatusTimer) {{
                clearInterval(snipePollStatusTimer);
                snipePollStatusTimer = null;
            }}
        }}

        function setSnipeDate(val) {{
            const inp = document.getElementById("snipeDateInput");
            if (inp) inp.value = val;
            const chips = document.querySelectorAll("#snipeDateChips .time-chip");
            chips.forEach(btn => {{
                if (btn.getAttribute("data-val") === val) {{
                    btn.classList.add("active");
                }} else {{
                    btn.classList.remove("active");
                }}
            }});
        }}

        function setSnipeTime(val) {{
            const inp = document.getElementById("snipePrefTimeInput");
            if (inp) inp.value = val;
            const chips = document.querySelectorAll("#snipeTimeChips .time-chip");
            chips.forEach(btn => {{
                if (btn.getAttribute("data-val") === val) {{
                    btn.classList.add("active");
                }} else {{
                    btn.classList.remove("active");
                }}
            }});
        }}

        function setSnipeInterval(val) {{
            const inp = document.getElementById("snipePollInterval");
            if (inp) inp.value = val;
            const chips = document.querySelectorAll("#snipeIntervalChips .time-chip");
            chips.forEach(btn => {{
                if (parseFloat(btn.getAttribute("data-val")) === parseFloat(val)) {{
                    btn.classList.add("active");
                }} else {{
                    btn.classList.remove("active");
                }}
            }});
            const disp = document.getElementById("snipeIntervalDisplay");
            if (disp) {{
                disp.textContent = val + " 秒";
            }}
            showToast(`已设置检查间隔为 ${{val}} 秒`, true);
        }}

        async function fetchSnipeStatus() {{
            try {{
                const res = await fetch("/api/snipe/status");
                const data = await res.json();
                const isRunning = !!data.running;
                currentSnipeRunning = isRunning;

                // 1. 同步功能专属栏余量监测按钮与活动状态
                const featBtn = document.getElementById("featureSnipeBtn");
                const featActive = document.getElementById("featureSnipeActiveBtn");
                if (isRunning) {{
                    if (featBtn) featBtn.style.display = "none";
                    if (featActive) featActive.style.display = "inline-flex";
                }} else {{
                    if (featBtn) featBtn.style.display = "inline-flex";
                    if (featActive) featActive.style.display = "none";
                }}

                // 2. 同步弹窗内详情卡片与操作按钮
                const infoCard = document.getElementById("snipeInfoCard");
                const btnStop = document.getElementById("btnStopSnipe");
                const btnStart = document.getElementById("btnStartSnipe");
                const infoStadium = document.getElementById("snipeInfoStadium");
                const infoDate = document.getElementById("snipeInfoDate");
                const infoPref = document.getElementById("snipeInfoTime");
                const infoCount = document.getElementById("snipeInfoPollCount");
                const infoDesc = document.getElementById("snipeInfoStatusDesc");

                if (infoStadium && data.stadium_name) infoStadium.innerText = data.stadium_name;
                if (infoDate && data.target_date) infoDate.innerText = data.target_date;
                if (infoPref && data.preferred_time) infoPref.innerText = data.preferred_time;
                if (infoCount) infoCount.innerText = "已检查 " + (data.poll_count || 0) + " 次";
                if (infoDesc && data.status_text) infoDesc.innerText = data.status_text;

                if (isRunning) {{
                    if (infoCard) infoCard.style.display = "block";
                    if (btnStop) btnStop.style.display = "inline-block";
                    if (btnStart) {{
                        btnStart.innerText = "🟢 余量监测中";
                        btnStart.disabled = true;
                    }}
                }} else {{
                    if (infoCard) infoCard.style.display = "none";
                    if (btnStop) btnStop.style.display = "none";
                    if (btnStart) {{
                        btnStart.innerText = "🚀 启动余量监测";
                        btnStart.disabled = false;
                    }}
                }}
            }} catch(e) {{}}
        }}

        async function startSnipeTask() {{
            const targetDate = (document.getElementById("snipeDateInput").value || "").trim();
            const prefTime = (document.getElementById("snipePrefTimeInput").value || "").trim();
            const pollInterval = parseFloat(document.getElementById("snipePollInterval").value || "{SNIPE_DEFAULT_POLL_INTERVAL}");
            const fallbackNearest = document.getElementById("snipeFallbackNearest").checked;

            if (!targetDate) {{
                await customAlert("请选择入场日期", "warning", "提示");
                return;
            }}
            if (!prefTime) {{
                await customAlert("请先输入或选择目标时段 (如 19:30-21:00)", "warning", "提示");
                return;
            }}

            showToast("⏳ 正在启动实时余量监测...", true);
            const btnStart = document.getElementById("btnStartSnipe");
            if (btnStart) {{
                btnStart.disabled = true;
                btnStart.innerText = "⏳ 正在启动...";
            }}
            try {{
                const res = await fetch("/api/snipe/start", {{
                    method: "POST",
                    headers: {{"Content-Type": "application/json"}},
                    body: JSON.stringify({{
                        target_date: targetDate,
                        preferred_time: prefTime,
                        poll_interval: pollInterval,
                        fallback_nearest: fallbackNearest
                    }})
                }});
                const data = await res.json();
                if (data.success) {{
                    showToast(data.info || "🎉 余量监测已开启，正在检查空余名额", true);
                    fetchSnipeStatus();
                    if (!snipePollStatusTimer) {{
                        snipePollStatusTimer = setInterval(fetchSnipeStatus, 1500);
                    }}
                }} else {{
                    if (btnStart) {{
                        btnStart.disabled = false;
                        btnStart.innerText = "🚀 启动余量监测";
                    }}
                    await customAlert(data.info || "未知错误", "error", "启动失败");
                }}
            }} catch(e) {{
                if (btnStart) {{
                    btnStart.disabled = false;
                    btnStart.innerText = "🚀 启动余量监测";
                }}
                await customAlert("余量监测启动失败，请检查网络后重试", "error");
            }}
        }}

        async function stopSnipeTask() {{
            if (!await customConfirm("确认停止余量监测吗？已成功的预约仍然有效，正在提交的请求请在预约记录中核对结果。", "停止余量监测", {{ isDanger: true, confirmText: "停止监测" }})) return;
            showToast("⏳ 正在停止余量监测任务...", true);
            const btnStop = document.getElementById("btnStopSnipe");
            if (btnStop) {{
                btnStop.disabled = true;
                btnStop.innerText = "⏳ 正在停止...";
            }}
            try {{
                const res = await fetch("/api/snipe/stop", {{
                    method: "POST",
                    headers: {{"Content-Type": "application/json"}}
                }});
                const data = await res.json();
                if (data.success) {{
                    showToast(data.info || "已停止余量监测任务", true);
                    fetchSnipeStatus();
                }} else {{
                    if (btnStop) {{
                        btnStop.disabled = false;
                        btnStop.innerText = "⏹️ 停止余量监测";
                    }}
                    await customAlert(data.info || "未知错误", "error", "停止失败");
                }}
            }} catch(e) {{
                if (btnStop) {{
                    btnStop.disabled = false;
                    btnStop.innerText = "⏹️ 停止余量监测";
                }}
                await customAlert("停止监测请求失败，请检查任务状态后重试", "error");
            }}
        }}

        async function reloginSession() {{
            showToast("⏳ 正在尝试重新登录...", true);
            try {{
                const r = await fetch('/api/relogin', {{
                    method: 'POST',
                    headers: {{'Content-Type': 'application/json'}}
                }});
                const data = await r.json();
                if (data.success) {{
                    showToast(data.info || "🎉 已重新登录，可以继续预约", true);
                    setTimeout(() => location.reload(), 900);
                }} else {{
                    await customAlert(data.info || "自动重新登录未成功，请扫码登录或通过小程序登录", "warning", "登录提醒");
                }}
            }} catch(e) {{
                await customAlert("重新登录请求失败，请检查网络后重试", "error");
            }}
        }}

        async function setManualToken() {{
            const token = await customPrompt("请输入登录凭证（PHPSESSID）：", "", "手动填写登录凭证");
            if (!token || !token.trim()) return;
            showToast("⏳ 正在验证并保存登录凭证...", true);
            try {{
                const r = await fetch('/api/set_token', {{
                    method: 'POST',
                    headers: {{'Content-Type': 'application/json'}},
                    body: JSON.stringify({{ token: token.trim() }})
                }});
                const data = await r.json();
                if (data.success) {{
                    await customAlert(data.info, "success", "登录凭证已保存");
                    location.reload();
                }} else {{
                    await customAlert(data.info || "验证未通过", "error", "保存失败");
                }}
            }} catch(e) {{
                await customAlert("操作未完成，请检查网络后重试", "error");
            }}
        }}

        async function harvestSession() {{
            const tipMsg = "【💡 小程序登录说明】\\n\\n" +
                "1. 电脑桌面必须已有【厦大体育】快捷方式图标（.lnk），系统才能自动唤起；\\n" +
                "2. 启动后请确保电脑微信处于登录状态；\\n" +
                "3. 请在打开的小程序主页面中点击【场馆预约】；\\n" +
                "4. 获取登录凭证后系统会自动关闭小程序并刷新页面。\\n\\n" +
                "是否立即启动？";
            if (!await customConfirm(tipMsg, "小程序登录说明", {{ confirmText: "立即启动小程序", cancelText: "取消" }})) return;
            showToast("⏳ 正在唤起小程序，请在窗口中登录并点击【场馆预约】...", true);
            try {{
                const r = await fetch('/api/harvest', {{
                    method: 'POST',
                    headers: {{'Content-Type': 'application/json'}}
                }});
                const data = await r.json();
                if (data.success) {{
                    await customAlert("登录成功，页面即将刷新。", "success", "🎉 登录成功");
                    location.reload();
                }} else {{
                    await customAlert(data.info || "请确认电脑桌面有【厦大体育】快捷方式、微信已登录并点击了【场馆预约】", "error", "小程序登录未完成");
                }}
            }} catch(e) {{
                await customAlert("操作未完成，请检查网络后重试", "error");
            }}
        }}

        async function bookSlot(intervalId, date, timeRange, targetBtn = null) {{
            // 准确获取被点击的立即预约按钮，必须在 await customConfirm 之前获取，绝不能在 await 之后使用 window.event.target
            const originBtn = targetBtn || (window.event && window.event.target ? (window.event.target.closest('.btn-book') || (window.event.target.classList.contains('btn-book') ? window.event.target : null)) : null);

            if (!await customConfirm(`确认预约【${{date}} ${{timeRange}}】的健身房名额吗？`, "预约确认", {{ confirmText: "提交预约", cancelText: "取消" }})) return;

            let originText = "";
            if (originBtn) {{
                originBtn.disabled = true;
                originText = originBtn.innerText;
                originBtn.innerText = "预约提交中...";
            }}

            try {{
                const r = await fetch('/api/book', {{
                    method: 'POST',
                    headers: {{'Content-Type': 'application/json'}},
                    body: JSON.stringify({{interval_id: intervalId, date: date, time: timeRange}})
                }});
                const res = await r.json();
                if (res.success) {{
                    await customAlert(res.info || '预约成功，请按预约时间到场。', "success", "🎉 预约成功");
                    location.reload();
                }} else {{
                    // 如果提示凭证失效，先尝试纯 HTTP 自动续期并重试
                    if (res.need_harvest || (res.info && (res.info.includes("登录") || res.info.includes("过期") || res.info.includes("失效")))) {{
                        showToast("⚠️ 登录已过期，正在尝试重新登录并再次提交预约...", true);
                        try {{
                            const relR = await fetch('/api/relogin', {{
                                method: 'POST',
                                headers: {{'Content-Type': 'application/json'}}
                            }});
                            const rel = await relR.json();
                            if (rel.success) {{
                                showToast("🎉 已重新登录，正在提交预约...", true);
                                setTimeout(() => bookSlot(intervalId, date, timeRange, originBtn), 600);
                                return;
                            }} else {{
                                if (await customConfirm("自动重新登录未成功，是否通过小程序登录？", "登录已过期", {{ confirmText: "启动小程序", cancelText: "取消" }})) {{
                                    harvestSession();
                                    return;
                                }}
                            }}
                        }} catch(e) {{}}
                    }}
                    if (originBtn) {{
                        originBtn.disabled = false;
                        originBtn.innerText = originText;
                    }}
                    await customAlert(res.info || '预约未完成，请刷新场次余量后重试；如提交结果未知，请先核对预约记录', "warning", "预约未成功");
                }}
            }} catch(err) {{
                if (originBtn) {{
                    originBtn.disabled = false;
                    originBtn.innerText = originText;
                }}
                await customAlert("预约提交结果未知，请先核对预约记录，再决定是否重试", "error");
            }}
        }}

        function copyHwidCode(code) {{
            if (navigator.clipboard && navigator.clipboard.writeText) {{
                navigator.clipboard.writeText(code).then(() => {{
                    showToast("🎉 设备识别码已复制");
                }}).catch(() => {{
                    _fallbackCopyHwid(code);
                }});
            }} else {{
                _fallbackCopyHwid(code);
            }}
        }}

        function _fallbackCopyHwid(text) {{
            const input = document.getElementById("hwidDisplayInput");
            if (input) {{
                input.select();
                document.execCommand("copy");
                showToast("🎉 设备识别码已复制");
            }}
        }}

        function openLicenseModal() {{
            const modal = document.getElementById("licenseModalOverlay");
            if (modal) modal.style.display = "flex";
            const btn = document.getElementById("btnSubmitActivation");
            if (btn) {{
                btn.disabled = false;
                btn.innerText = "🚀 激活";
            }}
        }}

        function closeLicenseModal() {{
            const modal = document.getElementById("licenseModalOverlay");
            if (modal) modal.style.display = "none";
            const btn = document.getElementById("btnSubmitActivation");
            if (btn) {{
                btn.disabled = false;
                btn.innerText = "🚀 激活";
            }}
        }}

        function handleLicenseFileImport(e) {{
            const file = e.target.files[0];
            if (!file) return;
            const reader = new FileReader();
            reader.onload = function(evt) {{
                const input = document.getElementById("licenseCodeInput");
                if (input) input.value = evt.target.result.trim();
                showToast("📁 授权文件已导入，请点击【激活】");
            }};
            reader.readAsText(file);
        }}

        async function submitLicenseActivation() {{
            const codeInput = document.getElementById("licenseCodeInput");
            const feedback = document.getElementById("licenseFeedbackMsg");
            const btn = document.getElementById("btnSubmitActivation");
            const val = codeInput ? codeInput.value.trim() : "";

            if (!val) {{
                if (feedback) {{
                    feedback.style.color = "#dc2626";
                    feedback.innerText = "❌ 请先粘贴激活码或导入 license.lic 文件！";
                }}
                return;
            }}

            if (btn) {{
                btn.disabled = true;
                btn.innerText = "⏳ 正在验证激活信息...";
            }}
            if (feedback) {{
                feedback.style.color = "#2563eb";
                feedback.innerText = "正在验证激活信息...";
            }}

            try {{
                const res = await fetch("/api/license/activate", {{
                    method: "POST",
                    headers: {{ "Content-Type": "application/json" }},
                    body: JSON.stringify({{ license_key: val }})
                }});
                const data = await res.json();
                if (data.success) {{
                    if (feedback) {{
                        feedback.style.color = "#16a34a";
                        feedback.innerText = data.info || "🎉 激活成功！";
                    }}
                    showToast(data.info || "🎉 激活成功！正在解锁系统...");
                    setTimeout(() => {{
                        window.location.reload();
                    }}, 1200);
                }} else {{
                    if (feedback) {{
                        feedback.style.color = "#dc2626";
                        feedback.innerText = "❌ " + (data.info || "激活失败，请核对后重试");
                    }}
                    if (btn) {{
                        btn.disabled = false;
                        btn.innerText = "🚀 激活";
                    }}
                }}
            }} catch (err) {{
                if (feedback) {{
                    feedback.style.color = "#dc2626";
                    feedback.innerText = "激活请求失败，请检查网络后重试";
                }}
                if (btn) {{
                    btn.disabled = false;
                    btn.innerText = "🚀 激活";
                }}
            }}
        }}

        // 全局模态框点击外部背景 (Backdrop) 自动关闭
        document.addEventListener("click", function(e) {{
            const customModal = document.getElementById("customDialogModal");
            if (customModal && e.target === customModal) {{
                _closeCustomDialog(false);
            }}
            const notifModal = document.getElementById("notifyModal");
            if (notifModal && e.target === notifModal) {{
                closeNotifyModal();
            }}
            const ordersModal = document.getElementById("myOrdersModal");
            if (ordersModal && e.target === ordersModal) {{
                closeMyOrdersModal();
            }}
            const licModal = document.getElementById("licenseModalOverlay");
            if (licModal && e.target === licModal) {{
                closeLicenseModal();
            }}
            const schedModal = document.getElementById("schedulerModal");
            if (schedModal && e.target === schedModal) {{
                closeSchedulerModal();
            }}
            const snpModal = document.getElementById("snipeModal");
            if (snpModal && e.target === snpModal) {{
                closeSnipeModal();
            }}
        }});

        // 全局键盘快捷响应 (Esc 退出活动弹窗，Enter 确认弹窗)
        document.addEventListener("keydown", function(e) {{
            if (e.key === "Escape") {{
                const customModal = document.getElementById("customDialogModal");
                if (customModal && customModal.style.display === "flex") {{
                    _closeCustomDialog(false);
                    return;
                }}
                const notifModal = document.getElementById("notifyModal");
                if (notifModal && notifModal.style.display === "flex") {{
                    closeNotifyModal();
                    return;
                }}
                const ordersModal = document.getElementById("myOrdersModal");
                if (ordersModal && ordersModal.style.display === "flex") {{
                    closeMyOrdersModal();
                    return;
                }}
                const licModal = document.getElementById("licenseModalOverlay");
                if (licModal && licModal.style.display === "flex") {{
                    closeLicenseModal();
                    return;
                }}
                const schedModal = document.getElementById("schedulerModal");
                if (schedModal && schedModal.style.display === "flex") {{
                    closeSchedulerModal();
                    return;
                }}
                const snpModal = document.getElementById("snipeModal");
                if (snpModal && snpModal.style.display === "flex") {{
                    closeSnipeModal();
                    return;
                }}
            }} else if (e.key === "Enter") {{
                const customModal = document.getElementById("customDialogModal");
                if (customModal && customModal.style.display === "flex") {{
                    const inputWrap = document.getElementById("customDialogInputWrap");
                    const isPrompt = inputWrap && inputWrap.style.display !== "none";
                    if (isPrompt) {{
                        const inputEl = document.getElementById("customDialogInput");
                        _closeCustomDialog(inputEl ? inputEl.value.trim() : "");
                    }} else {{
                        _closeCustomDialog(true);
                    }}
                }}
            }}
        }});
    </script>

    <!-- 软件授权中心弹窗 (一机一码防护) -->
    <div id="licenseModalOverlay" class="custom-dialog-overlay" style="display: {license_modal_display}; z-index: 3000;">
        <div class="custom-dialog-card" style="max-width: 500px;">
            <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 16px; border-bottom: 1px solid #f1f5f9; padding-bottom: 12px;">
                <div style="display: flex; align-items: center; gap: 8px;">
                    <span style="font-size: 22px;">🔒</span>
                    <h3 style="margin: 0; font-size: 17px; font-weight: 700; color: #0f172a;">软件激活</h3>
                </div>
                <button type="button" onclick="closeLicenseModal()" style="background: none; border: none; font-size: 22px; color: #94a3b8; cursor: pointer; padding: 4px; line-height: 1;">&times;</button>
            </div>

            <div style="margin-bottom: 16px;">
                <label style="display: block; font-size: 13px; font-weight: 700; color: #334155; margin-bottom: 6px;">
                    💻 设备识别码:
                </label>
                <div style="display: flex; gap: 8px;">
                    <input type="text" id="hwidDisplayInput" value="{hwid}" readonly class="form-input" style="font-family: monospace; font-size: 14px; font-weight: 700; text-align: center; background: #f8fafc; letter-spacing: 1px; color: #1e293b;">
                    <button type="button" class="btn-action btn-primary" onclick="copyHwidCode(document.getElementById('hwidDisplayInput').value)" style="white-space: nowrap; font-weight: 600; padding: 8px 14px;">
                        📋 一键复制
                    </button>
                </div>
                <p style="font-size: 12px; color: #64748b; margin-top: 6px; line-height: 1.5;">
                    💡 激活信息与当前设备绑定。请复制设备识别码，发送给作者以获取激活码或授权文件（license.lic）。
                </p>
            </div>

            <div style="margin-bottom: 16px;">
                <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 6px;">
                    <label style="font-size: 13px; font-weight: 700; color: #334155;">🔑 输入激活码或导入授权文件：</label>
                    <label class="btn-action" style="cursor: pointer; font-size: 12px; padding: 4px 10px; display: inline-flex; align-items: center; gap: 4px;">
                        📁 导入 license.lic
                        <input type="file" accept=".lic,.txt,.json" style="display: none;" onchange="handleLicenseFileImport(event)">
                    </label>
                </div>
                <textarea id="licenseCodeInput" placeholder="请粘贴激活码，也可点击上方按钮导入 license.lic 授权文件" rows="3" class="form-input" style="font-family: monospace; font-size: 12px; resize: vertical; line-height: 1.4;"></textarea>
            </div>

            <div id="licenseFeedbackMsg" style="margin-bottom: 14px; font-size: 13px; text-align: center; min-height: 20px; font-weight: 600;"></div>

            <div style="display: flex; gap: 10px;">
                <button type="button" class="btn-action" onclick="closeLicenseModal()" style="flex: 1; padding: 9px;">关闭</button>
                <button type="button" id="btnSubmitActivation" class="dialog-btn-confirm success" onclick="submitLicenseActivation()" style="flex: 2; padding: 9px; font-size: 14px; font-weight: 700; border-radius: 8px; cursor: pointer; border: none;">
                    🚀 激活
                </button>
            </div>
        </div>
    </div>
</body>
</html>
"""

def render_qr_login_page(is_already_logged_in: bool = False, phpsessid_masked: str = "", cas_username: str = "") -> str:
    """生成企业微信扫码登录页面，手机扫码授权后自动置换凭证并跳转预约大厅"""
    already_in_banner = ""
    if is_already_logged_in:
        already_in_banner = f"""
        <div style="background: #ecfdf5; border: 1px solid #a7f3d0; color: #065f46; padding: 10px 18px; border-radius: 10px; margin-bottom: 20px; font-size: 13px; text-align: center;">
            ✨ 您已登录，可以直接
            <a href="/" style="color: #047857; font-weight: 700; text-decoration: underline; margin-left: 4px;">进入预约大厅 →</a>
        </div>
        """

    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>体育馆预约助手 · 登录</title>
    <style>
        :root {{
            --primary: #0f4c81;
            --primary-light: #1976d2;
            --accent: #d4af37;
            --success: #10b981;
            --bg-gradient: linear-gradient(135deg, #0d1b2a 0%, #1b263b 50%, #293241 100%);
            --card-bg: rgba(255, 255, 255, 0.96);
        }}
        * {{
            box-sizing: border-box;
            margin: 0;
            padding: 0;
            font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, "PingFang SC", "Microsoft YaHei", sans-serif;
        }}
        body {{
            min-height: 100vh;
            background: var(--bg-gradient);
            display: flex;
            align-items: center;
            justify-content: center;
            padding: 20px;
            color: #333;
        }}
        .container {{
            width: 100%;
            max-width: 580px;
            background: var(--card-bg);
            border-radius: 20px;
            box-shadow: 0 25px 50px -12px rgba(0, 0, 0, 0.5);
            overflow: hidden;
            backdrop-filter: blur(16px);
            border: 1px solid rgba(255, 255, 255, 0.2);
        }}
        .header {{
            background: linear-gradient(135deg, var(--primary) 0%, #002244 100%);
            color: white;
            padding: 24px 28px;
            text-align: center;
            border-bottom: 4px solid var(--accent);
        }}
        .header h1 {{
            font-size: 21px;
            font-weight: 700;
            letter-spacing: 1px;
            margin-bottom: 6px;
        }}
        .header p {{
            font-size: 13px;
            opacity: 0.85;
        }}
        .content {{
            padding: 30px 28px;
            display: flex;
            flex-direction: column;
            align-items: center;
        }}
        .qr-box {{
            position: relative;
            width: 240px;
            height: 240px;
            background: #ffffff;
            border: 2px solid #e2e8f0;
            border-radius: 16px;
            padding: 12px;
            box-shadow: 0 10px 25px rgba(0,0,0,0.06);
            display: flex;
            align-items: center;
            justify-content: center;
            margin-bottom: 18px;
        }}
        .qr-box img {{
            width: 100%;
            height: 100%;
            object-fit: contain;
            border-radius: 8px;
        }}
        .status-badge {{
            display: inline-flex;
            align-items: center;
            gap: 8px;
            padding: 8px 18px;
            border-radius: 30px;
            font-size: 14px;
            font-weight: 600;
            margin-bottom: 18px;
            background: #eef2f6;
            color: #475569;
            transition: all 0.3s;
        }}
        .status-badge.scanning {{
            background: #e0f2fe;
            color: #0369a1;
        }}
        .status-badge.confirming {{
            background: #fef3c7;
            color: #b45309;
        }}
        .status-badge.success {{
            background: #dcfce7;
            color: #15803d;
        }}
        .status-badge.expired {{
            background: #fee2e2;
            color: #b91c1c;
        }}
        .pulse-dot {{
            width: 9px;
            height: 9px;
            border-radius: 50%;
            background: currentColor;
            display: inline-block;
            animation: pulse 1.5s infinite;
        }}
        @keyframes pulse {{
            0% {{ transform: scale(0.8); opacity: 0.5; }}
            50% {{ transform: scale(1.2); opacity: 1; }}
            100% {{ transform: scale(0.8); opacity: 0.5; }}
        }}
        .tips {{
            font-size: 13px;
            color: #64748b;
            text-align: center;
            line-height: 1.6;
            max-width: 440px;
            margin-bottom: 16px;
        }}
        .refresh-btn {{
            margin-top: 10px;
            padding: 8px 18px;
            background: #f1f5f9;
            border: 1px solid #cbd5e1;
            border-radius: 8px;
            font-size: 13px;
            color: #334155;
            cursor: pointer;
            transition: all 0.2s;
        }}
        .refresh-btn:hover {{
            background: #e2e8f0;
        }}
        .success-card {{
            width: 100%;
            background: #f0fdf4;
            border: 1px solid #bbf7d0;
            border-radius: 12px;
            padding: 20px;
            text-align: center;
            display: none;
            animation: fadeIn 0.4s ease;
        }}
        .btn-enter {{
            display: inline-block;
            margin-top: 14px;
            padding: 12px 28px;
            background: linear-gradient(135deg, #10b981 0%, #059669 100%);
            color: white;
            text-decoration: none;
            border-radius: 10px;
            font-size: 15px;
            font-weight: 700;
            box-shadow: 0 4px 12px rgba(16, 185, 129, 0.3);
            transition: all 0.2s;
        }}
        .btn-enter:hover {{
            transform: translateY(-2px);
            box-shadow: 0 6px 16px rgba(16, 185, 129, 0.4);
        }}
        .nav-links {{
            margin-top: 20px;
            font-size: 13px;
            display: flex;
            gap: 16px;
        }}
        .nav-links a {{
            color: #64748b;
            text-decoration: none;
        }}
        .nav-links a:hover {{
            color: var(--primary-light);
            text-decoration: underline;
        }}
        .toast {{
            position: fixed;
            bottom: 25px;
            left: 50%;
            transform: translateX(-50%);
            background: #1e293b;
            color: white;
            padding: 10px 22px;
            border-radius: 30px;
            font-size: 13px;
            box-shadow: 0 10px 25px rgba(0,0,0,0.3);
            opacity: 0;
            pointer-events: none;
            transition: opacity 0.3s;
            z-index: 999;
        }}
        .toast.show {{
            opacity: 1;
        }}
        @keyframes fadeIn {{
            from {{ opacity: 0; transform: translateY(8px); }}
            to {{ opacity: 1; transform: translateY(0); }}
        }}
    </style>
</head>
<body>
    <div class="container">
        <div class="header">
            <h1>体育馆预约助手</h1>
            <p>使用厦门大学统一身份认证账号或企业微信扫码登录</p>
        </div>
        <div class="content">
            {already_in_banner}

            <!-- 二维码区 -->
            <div class="qr-box" id="qrBox">
                <img id="qrImg" src="" alt="二维码加载中...">
            </div>

            <!-- 状态胶囊 -->
            <div class="status-badge scanning" id="statusBadge">
                <span class="pulse-dot"></span>
                <span id="statusText">正在加载登录二维码...</span>
            </div>

            <p class="tips" id="instructionTip">
                请打开手机上的 <strong>企业微信 APP</strong>，点击右上角【+】→【扫一扫】扫描上方二维码。<br>
                扫码后在手机端点击<strong>【确认登录】</strong>，登录完成后将进入预约大厅。
            </p>

            <button class="refresh-btn" id="refreshBtn" onclick="refreshQr()" style="display: none;">
                🔄 刷新二维码
            </button>

            <!-- 账号密码登录区 -->
            <form id="pwForm" onsubmit="return pwLogin(event)" style="margin: 22px auto 0; max-width: 320px; text-align: left;">
                <div style="text-align: center; font-size: 12px; color: #94a3b8; margin-bottom: 10px;">—— 或使用统一身份认证账号密码登录 ——</div>
                <input name="username" id="pwUser" value="{_html(cas_username)}" placeholder="学号 / 工号" autocomplete="username" required
                       style="width: 100%; box-sizing: border-box; padding: 9px 12px; margin-bottom: 8px; border: 1px solid #cbd5e1; border-radius: 8px; font-size: 14px;">
                <input name="password" id="pwPass" type="password" placeholder="密码" autocomplete="current-password" required
                       style="width: 100%; box-sizing: border-box; padding: 9px 12px; margin-bottom: 8px; border: 1px solid #cbd5e1; border-radius: 8px; font-size: 14px;">
                <label style="display: flex; align-items: center; gap: 6px; font-size: 12px; color: #475569; margin-bottom: 10px;">
                    <input type="checkbox" id="pwRemember" checked> 在本机保存账号密码，用于自动重新登录
                </label>
                <button type="submit" class="refresh-btn" id="pwBtn" style="width: 100%; margin-top: 0; background: var(--primary); color: #fff; border-color: var(--primary);">
                    🔑 账号密码登录
                </button>
                <div id="pwMsg" style="font-size: 12px; color: #b91c1c; margin-top: 8px; min-height: 16px; text-align: center;"></div>
            </form>

            <!-- 成功跳转区 -->
            <div class="success-card" id="successCard">
                <div style="font-size: 18px; font-weight: 700; color: #166534; margin-bottom: 6px;">
                    登录成功
                </div>
                <div style="font-size: 13px; color: #15803d; margin-bottom: 12px;">
                    登录成功，正在进入预约大厅...
                </div>
                <div id="countdownTip" style="font-size: 12px; color: #4ade80;">正在跳转...</div>
                <a href="/" class="btn-enter">🏋️ 立即进入预约大厅</a>
            </div>

            <div class="nav-links">
                <a href="/">← 直接返回预约大厅</a>
                <a href="/api/check">🔍 检测登录状态</a>
            </div>
        </div>
    </div>

    <div class="toast" id="toast"></div>

    <script>
        let pollTimer = null;
        let isCompleted = false;

        function showToast(msg) {{
            const t = document.getElementById("toast");
            t.innerText = msg;
            t.classList.add("show");
            setTimeout(() => t.classList.remove("show"), 2500);
        }}

        async function initQr() {{
            isCompleted = false;
            document.getElementById("successCard").style.display = "none";
            document.getElementById("qrBox").style.display = "flex";
            document.getElementById("instructionTip").style.display = "block";
            document.getElementById("refreshBtn").style.display = "none";
            updateStatus("scanning", "正在加载登录二维码...");

            try {{
                const res = await fetch("/api/qr", {{method: "POST", headers: {{"Content-Type": "application/json"}}}});
                const data = await res.json();
                if (data.success) {{
                    document.getElementById("qrImg").src = data.qr_image;
                    updateStatus("scanning", "等待手机企业微信扫码...");
                    startPolling();
                }} else {{
                    updateStatus("expired", "初始化失败: " + (data.error || "未知错误"));
                    document.getElementById("refreshBtn").style.display = "inline-block";
                }}
            }} catch (err) {{
                updateStatus("expired", "连接失败，请检查网络后重试");
                document.getElementById("refreshBtn").style.display = "inline-block";
            }}
        }}

        function updateStatus(type, text) {{
            const b = document.getElementById("statusBadge");
            b.className = "status-badge " + type;
            document.getElementById("statusText").innerText = text;
        }}

        function startPolling() {{
            if (pollTimer) clearInterval(pollTimer);
            pollTimer = setInterval(async () => {{
                if (isCompleted) {{
                    clearInterval(pollTimer);
                    return;
                }}
                try {{
                    const res = await fetch("/api/qr_status", {{method: "POST", headers: {{"Content-Type": "application/json"}}}});
                    const data = await res.json();

                    if (data.code === "0") {{
                        updateStatus("scanning", data.desc || "等待手机企业微信扫码...");
                    }} else if (data.code === "2") {{
                        updateStatus("confirming", data.desc || "已扫码！请在手机企业微信上点击【确认登录】...");
                    }} else if (data.code === "1" || data.logged_in) {{
                        if (data.logged_in) {{
                            handleSuccess(data.data);
                        }} else {{
                            updateStatus("success", data.desc || "扫码已确认，正在完成登录...");
                        }}
                    }} else if (data.code === "3") {{
                        updateStatus("expired", "二维码已过期失效，请点击刷新");
                        clearInterval(pollTimer);
                        document.getElementById("refreshBtn").style.display = "inline-block";
                    }} else if (data.code === "error") {{
                        updateStatus("expired", data.desc || "登录未完成，请刷新二维码后重试");
                        clearInterval(pollTimer);
                        document.getElementById("refreshBtn").style.display = "inline-block";
                    }}
                }} catch (e) {{
                    console.error("轮询异常:", e);
                }}
            }}, 1200);
        }}

        function handleSuccess(resData) {{
            isCompleted = true;
            clearInterval(pollTimer);
            updateStatus("success", "🎉 登录成功");
            
            document.getElementById("qrBox").style.display = "none";
            document.getElementById("instructionTip").style.display = "none";
            document.getElementById("refreshBtn").style.display = "none";
            document.getElementById("successCard").style.display = "block";
            showToast("🎉 登录成功！正在进入预约大厅...");

            // 1.5 秒后自动跳转至预约主页
            setTimeout(() => {{
                window.location.href = "/";
            }}, 1500);
        }}

        function refreshQr() {{
            initQr();
        }}

        async function pwLogin(ev) {{
            ev.preventDefault();
            const btn = document.getElementById("pwBtn");
            const msg = document.getElementById("pwMsg");
            btn.disabled = true;
            msg.style.color = "#475569";
            msg.innerText = "正在登录，请稍候...";
            try {{
                const res = await fetch("/api/pw_login", {{
                    method: "POST",
                    headers: {{"Content-Type": "application/json"}},
                    body: JSON.stringify({{
                        username: document.getElementById("pwUser").value.trim(),
                        password: document.getElementById("pwPass").value,
                        remember: document.getElementById("pwRemember").checked
                    }})
                }});
                const data = await res.json();
                if (data.success) {{
                    msg.innerText = "";
                    document.getElementById("pwForm").style.display = "none";
                    handleSuccess(data.data);
                }} else {{
                    msg.style.color = "#b91c1c";
                    msg.innerText = data.error || "登录失败";
                }}
            }} catch (e) {{
                msg.style.color = "#b91c1c";
                msg.innerText = "连接失败，请检查网络后重试";
            }} finally {{
                btn.disabled = false;
            }}
            return false;
        }}

        window.onload = initQr;
    </script>
</body>
</html>
"""

