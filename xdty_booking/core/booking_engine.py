import base64
import random
import time
import logging
import threading
from typing import Dict, Any, Optional, Callable, Tuple
from datetime import datetime, timedelta
from requests.exceptions import Timeout
from xdty_booking.api.endpoints import XdtyApi
from xdty_booking.solver.captcha_solver import CaptchaSolver
from xdty_booking.config import AppConfig, SNIPE_DEFAULT_POLL_INTERVAL
from xdty_booking.core.models import SlotItem, TimeSlotGroup
from xdty_booking.notify.notifier import Notifier

logger = logging.getLogger(__name__)

_SESSION_ERROR_KEYWORDS = ("登录", "失效", "PHPSESSID", "token", "未授权", "401")
_CAPTCHA_ERROR_PHRASES = ("行为验证", "点选验证", "验证失败", "验证已过期")


def _is_session_error(info: str) -> bool:
    text = str(info or "")
    return any(keyword in text for keyword in _SESSION_ERROR_KEYWORDS)


def _is_captcha_error(info: str) -> bool:
    """判断 addOrder 返回是否属于验证码/行为验证失败，避免误伤预校验提示。"""
    text = str(info or "")
    if "验证码" in text:
        return True
    if "预校验" in text:
        return False
    return any(phrase in text for phrase in _CAPTCHA_ERROR_PHRASES)


def _next_poll_delay(poll_interval: float) -> float:
    """在基础轮询间隔上增加随机延迟，避免固定频率被识别。"""
    base = max(0.0, float(poll_interval))
    return base + random.uniform(0.0, min(5.0, base * 0.2))


def _skip_course_occupied(info: str = "计划时段被教学排课占用或场馆保留") -> Dict[str, Any]:
    return {
        "success": False,
        "skipped": True,
        "reason": "course_occupied",
        "info": f"{info}，已跳过当天预约，不改约其他时段"
    }

class BookingEngine:
    """
    高并发极速抢票与捡漏执行引擎：
    负责场次查询、智能时段就近降级、预校验 (chooseVerify)、验证码识别与极速提交 (addOrder)、通知联动与自愈。
    """
    def __init__(
        self,
        api: XdtyApi,
        captcha_solver: CaptchaSolver,
        config: AppConfig,
        notifier: Optional[Notifier] = None,
        on_session_expired: Optional[Callable[[], bool]] = None
    ):
        self.api = api
        self.solver = captcha_solver
        self.cfg = config
        self.notifier = notifier
        self.on_session_expired = on_session_expired
        if hasattr(config, "auth") and getattr(config.auth, "uid", None):
            self.api.set_uid(config.auth.uid)

    def resolve_target_date(self) -> str:
        """根据配置的日期偏移量换算目标日期 (YYYY-MM-DD)"""
        offset = self.cfg.target.target_date_offset
        target = datetime.now() + timedelta(days=offset)
        return target.strftime("%Y-%m-%d")

    def _revalidate_slot_binding(self, slot: SlotItem, group: TimeSlotGroup) -> Optional[Dict[str, Any]]:
        target = self.cfg.target
        try:
            fresh = self.api.get_intervals(
                venue_id=target.venue_id,
                stadium_id=target.stadium_id,
                category_id=target.category_id,
                user_range=target.user_range,
            )
        except Exception as e:
            logger.warning("场次复查请求失败: %s", type(e).__name__)
            info = "场次复查超时" if isinstance(e, (Timeout, TimeoutError)) else "场次复查请求失败"
            return {"success": False, "reason": "query_failed", "info": info}

        if fresh.status != 1:
            return {
                "success": False,
                "reason": "query_failed",
                "info": f"场次复查失败：{fresh.info or '场次接口返回异常'}",
            }

        bindings = {
            (fresh_group.date, fresh_group.time_range, fresh_slot.date)
            for fresh_group in fresh.time_slot_list
            for fresh_slot in fresh_group.slots
            if fresh_slot.interval_id == slot.interval_id and fresh_slot.column_id == slot.column_id
        }
        if bindings != {(slot.date, group.time_range, slot.date)}:
            return {
                "success": False,
                "reason": "slot_mapping_changed",
                "info": "场次编号与目标日期、时段或场地的绑定已变化，需重新查询",
            }
        return None

    def _resolve_captcha_requirement(self, target) -> Tuple[bool, str, Optional[Dict[str, Any]]]:
        """读取场馆配置，判断本次预约是否需要 clickWord 文字点选验证。

        返回 ``(是否需要验证码, 验证码类型, 不可预约时的失败结果)``。
        配置接口失败时沿用当前已确认的 clickWord 流程，避免因配置请求抖动
        直接放弃整次抢票。
        """
        try:
            cfg_res = self.api.get_venue_config(
                stadium_id=target.stadium_id,
                venue_id=target.venue_id,
                category_id=target.category_id,
            )
        except Exception as exc:
            logger.warning("获取场馆预约配置失败，沿用 clickWord 验证码流程: %s", type(exc).__name__)
            return True, "clickWord", None
        if not isinstance(cfg_res, dict) or cfg_res.get("status") != 1:
            logger.warning("场馆预约配置响应异常，沿用 clickWord 验证码流程")
            return True, "clickWord", None

        data = cfg_res.get("data") or {}
        info = data.get("info") if isinstance(data, dict) else None
        if not isinstance(info, dict):
            info = {}

        if info.get("isCanAppoint") is False:
            msg = str(info.get("isCanAppointMsg") or "当前场馆不可预约")
            return False, "none", {
                "success": False,
                "info": msg,
                "reason": "not_appointable",
                "capacity_full": ("满" in msg or "超额" in msg),
            }

        ctype = str(info.get("behavior_captcha_type") or "clickWord").strip() or "clickWord"
        if info.get("behavior_captcha") is False:
            return False, ctype, None
        return True, ctype, None

    def _obtain_clickword_verification(
        self, attempts: int = 3
    ) -> Tuple[Optional[str], Optional[Dict[str, Any]]]:
        """获取点选图、识别并提交校验。

        返回 ``(captchaVerification, 失败结果)``。登录失效、验证码类型不匹配、
        本地模型不可用等不可恢复错误会立即返回，由上层触发续登或通知，
        不再盲目重拉挑战；其余错误最多重试 ``attempts`` 次。
        """
        last_info = ""
        for attempt in range(1, attempts + 1):
            try:
                challenge = self.api.get_clickword_captcha()
            except Exception as exc:
                last_info = f"获取文字点选验证码请求失败: {type(exc).__name__}"
                logger.warning("获取文字点选验证失败 (第 %s/%s 次): %s", attempt, attempts, last_info)
                if attempt < attempts:
                    time.sleep(random.uniform(0.15, 0.3))
                continue

            if not isinstance(challenge, dict) or challenge.get("status") != 1:
                info = str(challenge.get("info") or "响应异常") if isinstance(challenge, dict) else "响应异常"
                if _is_session_error(info):
                    logger.warning("获取文字点选验证码失败，登录态可能失效: %s", info)
                    return None, {"success": False, "info": info, "reason": "captcha_failed"}
                last_info = info
                logger.warning("获取文字点选验证失败 (第 %s/%s 次): %s", attempt, attempts, info)
                if attempt < attempts:
                    time.sleep(random.uniform(0.15, 0.3))
                continue

            data = challenge.get("data")
            if not isinstance(data, dict):
                last_info = "Captcha/get 的 data 格式异常"
                logger.warning("获取文字点选验证失败 (第 %s/%s 次): %s", attempt, attempts, last_info)
                if attempt < attempts:
                    time.sleep(random.uniform(0.15, 0.3))
                continue

            captcha_type = str(data.get("captchaType") or "clickWord")
            if captcha_type != "clickWord":
                return None, {
                    "success": False,
                    "info": f"服务端要求暂不支持的验证码类型：{captcha_type}",
                    "reason": "captcha_unsupported",
                }

            try:
                image_b64 = str(data.get("originalImageBase64") or "").strip()
                if image_b64.startswith("data:") and "," in image_b64:
                    image_b64 = image_b64.split(",", 1)[1]
                if not image_b64:
                    raise ValueError("Captcha/get 未返回图片")
                image_bytes = base64.b64decode(image_b64)
                if not image_bytes:
                    raise ValueError("点选验证码图片为空")

                words = data.get("wordList")
                secret_key = str(data.get("secretKey") or "")
                challenge_token = str(data.get("challengeToken") or "")
                if not words or not secret_key or not challenge_token:
                    raise ValueError("Captcha/get 缺少 wordList/secretKey/challengeToken")

                point_json = self.solver.solve_clickword(image_bytes, words, secret_key)
                if not isinstance(point_json, str) or not point_json:
                    raise ValueError("点选识别未返回有效 pointJson")
            except Exception as exc:
                info = str(exc) or type(exc).__name__
                if not getattr(exc, "retryable", True):
                    logger.error("文字点选验证码无法在本机完成: %s", info)
                    return None, {
                        "success": False,
                        "info": f"文字点选验证码本地识别不可用：{info}",
                        "reason": "captcha_unavailable",
                    }
                last_info = f"文字点选验证码识别失败: {info}"
                logger.warning("获取文字点选验证失败 (第 %s/%s 次): %s", attempt, attempts, last_info)
                if attempt < attempts:
                    time.sleep(random.uniform(0.15, 0.3))
                continue

            # 本地模型识别很快，但服务端能看到“取图 → 提交校验”的总耗时。
            # 加入可配置的短暂随机等待，避免每次都呈现机械化的固定快速完成。
            delay_ms = random.randint(
                self.cfg.captcha.human_delay_min_ms,
                self.cfg.captcha.human_delay_max_ms)
            if delay_ms > 0:
                logger.debug("模拟人工点选耗时: %s ms", delay_ms)
                time.sleep(delay_ms / 1000.0)

            try:
                check_res = self.api.check_clickword_captcha(
                    challenge_token=challenge_token,
                    point_json=point_json,
                    captcha_type=captcha_type,
                )
            except Exception as exc:
                last_info = f"提交文字点选验证请求失败: {type(exc).__name__}"
                logger.warning("获取文字点选验证失败 (第 %s/%s 次): %s", attempt, attempts, last_info)
                if attempt < attempts:
                    time.sleep(random.uniform(0.15, 0.3))
                continue

            if not isinstance(check_res, dict) or check_res.get("status") != 1:
                info = str(check_res.get("info") or "响应异常") if isinstance(check_res, dict) else "响应异常"
                if _is_session_error(info):
                    logger.warning("提交文字点选验证失败，登录态可能失效: %s", info)
                    return None, {"success": False, "info": info, "reason": "captcha_failed"}
                last_info = f"文字点选验证码校验未通过: {info}"
                logger.warning("获取文字点选验证失败 (第 %s/%s 次): %s", attempt, attempts, last_info)
                if attempt < attempts:
                    time.sleep(random.uniform(0.15, 0.3))
                continue

            check_data = check_res.get("data")
            if not isinstance(check_data, dict):
                last_info = "Captcha/check 的 data 格式异常"
                logger.warning("获取文字点选验证失败 (第 %s/%s 次): %s", attempt, attempts, last_info)
                if attempt < attempts:
                    time.sleep(random.uniform(0.15, 0.3))
                continue
            verification = check_data.get("captchaVerification")
            if not verification:
                last_info = "Captcha/check 未返回 captchaVerification"
                logger.warning("获取文字点选验证失败 (第 %s/%s 次): %s", attempt, attempts, last_info)
                if attempt < attempts:
                    time.sleep(random.uniform(0.15, 0.3))
                continue
            logger.info("文字点选验证通过，captchaVerification 有效期 %s 秒",
                        check_data.get("expiresIn", "未知"))
            return str(verification), None

        return None, {
            "success": False,
            "info": last_info or "文字点选验证码获取或识别失败，未提交预约",
            "reason": "captcha_failed",
        }

    def _submit_slot(
        self,
        slot: SlotItem,
        group: Optional[TimeSlotGroup] = None,
        mode: str = "预约"
    ) -> Dict[str, Any]:
        """
        提交指定时段的预校验、验证码获取及极速下单流程
        """
        if slot.is_course_occupied:
            return _skip_course_occupied()
        if slot.is_locked:
            return {"success": False, "info": "该场次当前不可预约"}
        if group is None or group.date != slot.date or not all(
            (slot.interval_id, slot.column_id, slot.date, group.time_range)
        ):
            return {"success": False, "reason": "slot_mapping_changed", "info": "场次信息不完整，无法核验编号"}
        binding_error = self._revalidate_slot_binding(slot, group)
        if binding_error is not None:
            return binding_error

        target = self.cfg.target
        week = group.week
        week_name = group.week_name
        time_range = group.time_range

        # 1. 执行选场预校验 (chooseVerify)
        selected_payload = [{
            "date": slot.date,
            "week": week,
            "week_msg": week_name,
            "area_name": slot.area_name,
            "interval_time": time_range,
            "interval_id": slot.interval_id,
            "area_id": slot.column_id,
            "price": str(int(slot.price))
        }]
        try:
            verify_res = self.api.choose_verify(
                stadium_id=target.stadium_id,
                venue_id=target.venue_id,
                selected_slots=selected_payload
            )
        except Exception as e:
            logger.warning("选场预校验请求失败: %s", type(e).__name__)
            return {"success": False, "info": "选场预校验请求失败，请稍后重试", "reason": "precheck_error"}

        verify_status = verify_res.get("status") if isinstance(verify_res, dict) else None
        if verify_status not in (1, 0, -1):
            logger.warning("选场预校验返回了无法识别的响应")
            return {"success": False, "info": "选场预校验响应异常，请稍后重试", "reason": "precheck_error"}
        if verify_status != 1:
            info_msg = str(verify_res.get("info") or "选场预校验未通过")
            if "think\\Error" in info_msg or "/www/bdlp_h5_fitness_test" in info_msg:
                logger.warning("选场预校验返回服务端内部异常")
                return {"success": False, "info": "场馆服务端选场预校验异常，请稍后重试", "reason": "precheck_error"}
            logger.warning("服务端预校验未通过: %s", info_msg)
            if any(word in info_msg for word in ("课程", "排课", "教学占用", "教学排课占用")):
                return _skip_course_occupied(info_msg)
            return {
                "success": False,
                "info": info_msg,
                "slot": slot,
                "raw": verify_res,
                "capacity_full": ("满" in info_msg or "超额" in info_msg)
            }
        logger.info("选场预校验通过")

        # 2. 读取场馆配置并完成 clickWord 文字点选验证
        use_captcha, captcha_type, blocked = self._resolve_captcha_requirement(target)
        if blocked is not None:
            return blocked
        if use_captcha and captcha_type != "clickWord":
            return {
                "success": False,
                "info": f"服务端要求暂不支持的验证码类型：{captcha_type}",
                "reason": "captcha_unsupported",
            }
        captcha_verification = ""
        if use_captcha:
            captcha_verification, captcha_failure = self._obtain_clickword_verification()
            if captcha_failure is not None:
                return captcha_failure
            if not captcha_verification:
                return {"success": False, "info": "文字点选验证码获取或识别失败，未提交预约", "reason": "captcha_failed"}
        else:
            logger.info("场馆配置未要求行为验证码，直接提交预约")

        # 3. 提交预约订单并支持即时重试
        retry_count = max(1, self.cfg.scheduler.retry_count)
        last_order_res = {}
        for attempt in range(retry_count):
            captcha_note = "已通过文字点选校验" if captcha_verification else "无需验证码"
            logger.info(f"第 {attempt + 1}/{retry_count} 次发起预约提交 [{time_range}] ({captcha_note})...")
            try:
                order_res = self.api.add_order(
                    stadium_id=target.stadium_id,
                    venue_id=target.venue_id,
                    stadium_name=target.stadium_name,
                    project_name=target.project_name,
                    area_name=slot.area_name,
                    date=slot.date,
                    week=week,
                    week_msg=week_name,
                    interval_time=time_range,
                    interval_id=slot.interval_id,
                    area_id=slot.column_id,
                    captcha_verification=captcha_verification,
                    category_id=target.category_id,
                    price=slot.price
                )
                last_order_res = order_res
                logger.info(f"服务端响应: {order_res}")

                if isinstance(order_res, dict) and order_res.get("status") == 1:
                    logger.info("🎉 [成功] 预约成功！恭喜！")
                    result = {
                        "success": True,
                        "info": order_res.get("info", "预约成功"),
                        "data": order_res.get("data"),
                        "slot": slot,
                        "duplicate": bool(order_res.get("duplicate"))
                    }
                    # 触发即时通知
                    if not result["duplicate"] and self.notifier and self.notifier.is_enabled():
                        slot_dict = slot.to_dict()
                        slot_dict.update({
                            "stadium_name": target.stadium_name,
                            "time_range": time_range,
                            "mode": mode
                        })
                        try:
                            self.notifier.send_booking_success(slot_dict, order_res)
                        except Exception as ne:
                            logger.error("发送预约成功通知异常: %s", type(ne).__name__)
                    return result

                info_msg = str(order_res.get("info", "")) if isinstance(order_res, dict) else ""
                if isinstance(order_res, dict) and order_res.get("outcome_unknown"):
                    return {"success": False, "info": info_msg, "reason": "outcome_unknown"}
                if isinstance(order_res, dict) and order_res.get("in_progress"):
                    return {"success": False, "info": info_msg, "reason": "booking_in_progress"}
                if "think\\Error" in info_msg or "/www/bdlp_h5_fitness_test" in info_msg:
                    logger.error("预约提交返回服务端内部异常，无法确认订单是否落库")
                    return {
                        "success": False,
                        "info": "服务端处理异常，提交结果未知，请先在官方预约记录中核对",
                        "reason": "outcome_unknown",
                    }
                if any(word in info_msg for word in ("课程", "排课", "教学占用", "教学排课占用")):
                    return _skip_course_occupied(info_msg)
                if _is_captcha_error(info_msg):
                    if attempt + 1 >= retry_count:
                        logger.warning("最后一次预约提交仍提示验证码错误，结束重试")
                        break
                    logger.warning("提示验证码不匹配，正在重新获取文字点选验证码...")
                    time.sleep(random.uniform(0.15, 0.3))
                    new_verification, captcha_failure = self._obtain_clickword_verification()
                    if captcha_failure is not None:
                        return captcha_failure
                    if not new_verification:
                        return {"success": False, "info": "文字点选验证码识别失败，未再次提交预约", "reason": "captcha_failed"}
                    captcha_verification = new_verification
                    logger.info("已重新通过文字点选验证")
                elif "频繁" in info_msg:
                    if attempt + 1 >= retry_count:
                        logger.warning("最后一次预约提交仍提示操作频繁，结束重试")
                        break
                    time.sleep(random.uniform(0.9, 1.3))
                elif "满" in info_msg or "超额" in info_msg:
                    return {
                        "success": False,
                        "info": info_msg,
                        "raw": last_order_res,
                        "capacity_full": True
                    }
                else:
                    return {"success": False, "info": info_msg or "预约被服务端拒绝", "reason": "order_rejected"}

            except Exception as e:
                logger.error("预约请求发送异常: %s", type(e).__name__)
                return {"success": False, "info": "提交结果未知，请先核对官方预约记录", "reason": "outcome_unknown"}

            retry_delay = self.cfg.scheduler.retry_interval_ms / 1000.0
            time.sleep(retry_delay * random.uniform(0.85, 1.15))

        info_msg = last_order_res.get("info", "预约未完成") if isinstance(last_order_res, dict) else "请求超时或网络错误"
        logger.error(f"预约最终未完成: {info_msg}")
        return {
            "success": False,
            "info": info_msg,
            "raw": last_order_res,
            "capacity_full": ("满" in info_msg or "超额" in info_msg)
        }

    def execute_booking(
        self,
        target_date: Optional[str] = None,
        preferred_time: Optional[str] = None,
        interval_id: Optional[str] = None,
        check_availability: bool = False,
        fallback_nearest: Optional[bool] = None,
        mode: str = "预约"
    ) -> Dict[str, Any]:
        """
        执行一次完整的抢票/预约流程。
        若首选时段已满且开启 fallback_nearest，自动降级选取最近时段提交！
        """
        target = self.cfg.target
        target_date_str = target_date or self.resolve_target_date()
        target_time_str = preferred_time or target.preferred_time
        use_fallback = self.cfg.scheduler.fallback_nearest if fallback_nearest is None else fallback_nearest

        logger.info(f"开始执行场次预约: 场馆 [{target.stadium_name}], 目标日期 {target_date_str}, 首选时段 {target_time_str}")

        # 1. 查询场次
        try:
            intervals = self.api.get_intervals(
                venue_id=target.venue_id,
                stadium_id=target.stadium_id,
                category_id=target.category_id,
                user_range=target.user_range
            )
        except Exception as e:
            logger.error("查询场次列表网络异常: %s", type(e).__name__)
            return {"success": False, "info": "查询场次列表失败，请检查网络", "reason": "query_failed"}

        if getattr(intervals, "status", 1) != 1:
            err = f"查询场次失败: {getattr(intervals, 'info', '') or '服务端返回异常'}"
            logger.error(err)
            return {"success": False, "info": err, "reason": "query_failed"}

        # 2. 如果直接指定了 interval_id，优先以该 ID 预约
        if interval_id:
            group = None
            slot = None
            if hasattr(intervals, "find_by_id"):
                res = intervals.find_by_id(interval_id)
                if isinstance(res, tuple):
                    group, slot = res
            if slot:
                if (target_date and slot.date != target_date) or (preferred_time and group and group.time_range != preferred_time):
                    return {"success": False, "info": "所选场次与日期或时段不一致", "reason": "invalid_selection"}
                logger.info(f"按指定场次ID [{interval_id}] 预约: {slot.area_name} ({slot.date})")
                return self._submit_slot(slot, group, mode=mode)
            return {"success": False, "info": "所选场次不存在", "reason": "slot_missing"}

        # 3. 匹配首选目标时段
        group = None
        slot = None
        if hasattr(intervals, "find_slot_with_group"):
            res = intervals.find_slot_with_group(
                date=target_date_str,
                time_range=target_time_str,
                column_id=str(target.area_id)
            )
            if isinstance(res, tuple):
                group, slot = res
            else:
                res = intervals.find_slot_with_group(
                    date=target_date_str,
                    time_range=target_time_str
                )
                if isinstance(res, tuple):
                    group, slot = res

        if not slot and hasattr(intervals, "find_slot"):
            slot = intervals.find_slot(
                date=target_date_str,
                time_range=target_time_str,
                column_id=str(target.area_id)
            )
            if not slot:
                slot = intervals.find_slot(
                    date=target_date_str,
                    time_range=target_time_str
                )

        # 4. 判断首选时段名额
        if slot and slot.is_course_occupied:
            return _skip_course_occupied()
        preferred_available = bool(slot and slot.is_available and (slot.remaining_capacity > 0 or not check_availability))
        
        if slot and preferred_available:
            logger.info(
                f"锁定首选时段: {slot.area_name} ({slot.date} {target_time_str}), "
                f"场次ID: {slot.interval_id}, 剩余名额: {slot.remaining_capacity}人"
            )
            submit_res = self._submit_slot(slot, group, mode=mode)
            if submit_res.get("success"):
                return submit_res

            # 若首选下单失败但不是因为满人，或未开启降级，直接返回
            if not submit_res.get("capacity_full") or not use_fallback:
                return submit_res
            logger.warning(f"首选时段 [{target_time_str}] 下单被拒（名额已满），准备尝试就近降级...")

        # 5. 若首选时段无名额或下单被抢光，执行就近时段降级策略
        if not use_fallback:
            if not slot:
                err = f"未找到指定时段场次: 日期 {target_date_str}, 时段 {target_time_str}"
                logger.error(err)
                return {"success": False, "info": err, "reason": "slot_missing"}
            if getattr(slot, "is_locked", False) or slot.status == "locked" or (slot.selected == 0 and not slot.is_available):
                msg = f"该时段为教学排课占用，暂不对外开放个人预约 (0/{slot.max_count})"
            else:
                msg = f"该时段目前无空闲名额 (已约满 {slot.selected}/{slot.max_count})"
            logger.warning(msg)
            return {"success": False, "info": msg, "slot": slot, "full": True}

        logger.info(f"首选时段 [{target_time_str}] 暂无空余名额，启动【就近时段自动降级】算法...")
        candidates = []
        if hasattr(intervals, "find_nearest_available_slots"):
            res_c = intervals.find_nearest_available_slots(
                date=target_date_str,
                preferred_time=target_time_str,
                column_id=str(target.area_id)
            )
            if isinstance(res_c, list):
                candidates = res_c

        if not candidates:
            err = f"未找到指定时段场次: 日期 {target_date_str}, 时段 {target_time_str}"
            logger.error(err)
            return {"success": False, "info": err, "full": True, "reason": "slot_missing"}

        for c_group, c_slot in candidates:
            if slot and c_slot.interval_id == slot.interval_id:
                continue
            if c_slot.is_course_occupied:
                continue
            logger.info(
                f"⚡ 自动降级尝试就近时段: {c_group.time_range} ({c_slot.area_name}), "
                f"剩余: {c_slot.remaining_capacity}人 (已约 {c_slot.selected}/{c_slot.max_count})..."
            )
            fallback_res = self._submit_slot(c_slot, c_group, mode=f"{mode}（相邻时段：{c_group.time_range}）")
            if fallback_res.get("success"):
                fallback_res["fallback"] = True
                return fallback_res
            if not fallback_res.get("capacity_full"):
                return fallback_res

        logger.error(f"日期 {target_date_str} 的所有就近备选时段均尝试完毕，无可用名额")
        return {"success": False, "info": "首选时段及所有就近备选时段均已约满", "full": True}

    def snipe_booking(
        self,
        target_date: Optional[str] = None,
        preferred_time: Optional[str] = None,
        interval_id: Optional[str] = None,
        poll_interval: float = SNIPE_DEFAULT_POLL_INTERVAL,
        max_duration_seconds: int = 86400,
        fallback_nearest: bool = False,
        stop_event: Optional[threading.Event] = None,
        status_callback: Optional[Callable[[int, str], None]] = None
    ) -> Dict[str, Any]:
        """
        实时监听捡漏秒杀模式：
        高频检测目标场次，一旦有人退票释放名额，立刻毫秒级锁定并提交预约！
        支持长时间监听中的 Session 失效自动自愈与网络容错。
        """
        start_time = time.time()
        attempt = 0
        target_time_str = preferred_time or self.cfg.target.preferred_time
        target_date_str = target_date or self.resolve_target_date()
        logger.info(f"🚀 已启动捡漏监听模式 (目标: {target_date_str} {target_time_str}, 轮询间隔: {poll_interval}秒)...")

        while time.time() - start_time < max_duration_seconds:
            if stop_event and stop_event.is_set():
                logger.info("🛑 接收到终止信号，退出捡漏监听模式")
                return {"success": False, "info": "余量监测已停止"}

            attempt += 1
            if status_callback:
                status_callback(attempt, f"第 {attempt} 次检查：正在查询空余名额...")

            res = self.execute_booking(
                target_date=target_date,
                preferred_time=preferred_time,
                interval_id=interval_id,
                check_availability=True,
                fallback_nearest=fallback_nearest,
                mode="余量监测预约"
            )
            if res.get("success"):
                logger.info(f"🎉 捡漏成功！已完成预约: {res.get('info')}")
                if status_callback:
                    status_callback(attempt, f"预约成功：{res.get('info')}")
                return res

            if res.get("skipped"):
                logger.warning(f"⚠️ 目标时段已被课程占用，已停止捡漏: {res.get('info')}")
                if status_callback:
                    status_callback(attempt, f"⚠️ 课程占用跳过: {res.get('info')}")
                return res

            reason = res.get("reason")
            if reason in ("outcome_unknown", "booking_in_progress", "precheck_error",
                          "captcha_unsupported", "captcha_unavailable"):
                return res
            if reason == "not_appointable" and not res.get("capacity_full"):
                return res

            if not res.get("full"):
                info_msg = str(res.get("info", ""))
                # 检查是否为 Session 过期或登录凭证失效
                is_session_err = any(k in info_msg for k in ("登录", "失效", "PHPSESSID", "token", "401", "未授权"))
                if is_session_err and self.on_session_expired:
                    logger.warning(f"捡漏监听中检测到 Session 失效 ({info_msg})，触发自动自愈...")
                    try:
                        healed = self.on_session_expired()
                        if healed:
                            logger.info("✅ 捡漏监听 Session 自愈成功，继续监听！")
                            delay = _next_poll_delay(poll_interval)
                            if stop_event:
                                if stop_event.wait(delay):
                                    return {"success": False, "info": "余量监测已停止"}
                            else:
                                time.sleep(delay)
                            continue
                    except Exception as he:
                        logger.error(f"自愈过程异常: {he}")
                
                logger.warning(f"捡漏检测遇到非满员状态异常: {info_msg}，休眠重试...")

            if attempt % 30 == 0:
                logger.info(f"已持续监听 {attempt} 次，目标时段暂无退票，继续监控中...")

            delay = _next_poll_delay(poll_interval)
            if stop_event:
                if stop_event.wait(delay):
                    return {"success": False, "info": "余量监测已停止"}
            else:
                time.sleep(delay)

        return {"success": False, "info": "余量监测已结束，期间未完成预约"}
