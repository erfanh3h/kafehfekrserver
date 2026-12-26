from typing import Optional

from fastapi import APIRouter, BackgroundTasks, Form, Header, Depends, HTTPException

from Entities import Network_Exeptions
from Entities.Api_Services import get_current_user
from Entities.Security.sms_panel import SMSPanel
from Commons import static_functions

router = APIRouter(prefix='', tags=['auth'])

sms_panel = SMSPanel()
sms_panel.start_timer()


@router.post("/enter")
async def enter_user(background_tasks: BackgroundTasks, phone: str = Form(...)):
    from Entities.Api_Services import auth
    clean_phone = static_functions.clean_phone_number(phone)
    if not clean_phone or len(clean_phone) < 10:
        raise Network_Exeptions.raise422(details="شماره موبایل وارد شده معتبر نمی باشد")

    from Entities.Database import game_database
    from Entities.Api_Services.social.security import check_rate_limit
    if not static_functions.is_bot_phone(clean_phone):
        check_rate_limit(clean_phone, "auth_enter")
        config_data = game_database.config_manager.read_config() or {}
        maint_msg = static_functions.get_maintenance_block(config_data)
        if maint_msg:
            raise HTTPException(status_code=503, detail=maint_msg)

    existing_user = game_database.users_manager.read_user_by_phone(clean_phone)
    if existing_user and static_functions.check_ban_and_auto_unban(existing_user, game_database.users_manager):
        raise Network_Exeptions.raise403(details="حساب کاربری شما توسط مدیریت مسدود شده است.")

    if auth.check_not_in_game(clean_phone):
        if static_functions.is_bot_phone(clean_phone):
            # For bot logins, do NOT send any real SMS!
            sms_panel.set_bot_code(clean_phone, "1234")
            print(f"[Auth] Bot login detected for {clean_phone}. SMS sending strictly suppressed, code 1234 ready.")
            return {"result": True}

        background_tasks.add_task(sms_panel.send_code_to_user, clean_phone)
        return {"result": True}
    else:
        raise Network_Exeptions.raise403(details="بازیکن در بازی است")


@router.post("/code")
async def enter_code(phone: str = Form(...), code: str = Form(...), device_id: str = Form(...)):
    clean_phone = static_functions.clean_phone_number(phone)
    if not clean_phone:
        raise Network_Exeptions.raise422(details="شماره موبایل وارد شده معتبر نمی باشد")

    from Entities.Database import game_database
    from Entities.Api_Services.social.security import check_rate_limit
    if not static_functions.is_bot_phone(clean_phone):
        check_rate_limit(clean_phone, "auth_code")
        config_data = game_database.config_manager.read_config() or {}
        maint_msg = static_functions.get_maintenance_block(config_data)
        if maint_msg:
            raise HTTPException(status_code=503, detail=maint_msg)

    from Entities.Api_Services import auth
    if not auth.check_not_in_game(clean_phone):
        raise Network_Exeptions.raise403(details="بازیکن در بازی است")

    if sms_panel.check_code(user_number=clean_phone, code=code):
        from Entities import Security
        from Entities.Api_Services.social import realtime_bridge
        existing_user = game_database.users_manager.read_user_by_phone(clean_phone)
        if existing_user and static_functions.check_ban_and_auto_unban(existing_user, game_database.users_manager):
            raise Network_Exeptions.raise403(details="حساب کاربری شما توسط مدیریت مسدود شده است.")
        prev_device_id = str(existing_user.get("device_id", "") or "") if isinstance(existing_user, dict) else ""

        user_data = auth.enter_user(clean_phone, device_id)
        if not user_data:
            raise Network_Exeptions.raise422(details="User could not be found or registered")
        print(user_data.get('device_id', ''))
        # Terminate previous device session if signing in from a different device
        if prev_device_id and prev_device_id != str(device_id):
            realtime_bridge.force_logout_previous_device(str(user_data["_id"]), str(device_id))
        token = Security.create_access_token(
            data={'phone': clean_phone, 'id': user_data['_id'], 'device_id': device_id})
        print(await Security.extract_token(token))
        return {"user_data": user_data, "token": token}
    else:
        raise Network_Exeptions.raise422(details="کد تأیید وارد شده اشتباه یا منقضی شده است")


@router.post("/complete-data")
async def complete_user(authorization: str = Header(...), user=Depends(get_current_user), username: str = Form(...),
                        rep_id: Optional[str] = Form(None)):
    from Entities.Api_Services import auth
    auth.complete_user(user['_id'], username, rep_id)
    return {"result": True}
