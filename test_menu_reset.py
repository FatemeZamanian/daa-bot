import asyncio, os, sys, datetime
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.environ["DATABASE_URL"] = "sqlite+aiosqlite:////tmp/m.db"
from aiogram import Bot, Dispatcher, Router, F
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.context import FSMContext
from aiogram.types import Update, Message, Chat, User
from middlewares import AdminMenuResetState
from keyboards.admin import all_menu_texts

class St(StatesGroup): photo = State()
log = []
r1 = Router(); r2 = Router()
@r1.message(St.photo)
async def photo_only(m: Message): log.append("photo-prompt")
@r2.message(F.text == "💱 نرخ ارز")
async def rates(m: Message): log.append("rates")

async def main():
    dp = Dispatcher(storage=MemoryStorage())
    dp.update.outer_middleware(AdminMenuResetState([5], all_menu_texts()))
    dp.include_router(r1); dp.include_router(r2)
    bot = Bot("123:abc")
    async def feed(uid, text, i):
        m = Message(message_id=i, date=datetime.datetime.now(), chat=Chat(id=uid, type="private"),
                    from_user=User(id=uid, is_bot=False, first_name="x"), text=text)
        await dp.feed_update(bot, Update(update_id=i, message=m))
    for uid in (5, 6):
        key = __import__("aiogram.fsm.storage.base", fromlist=["StorageKey"]).StorageKey(bot.id, uid, uid)
        await dp.storage.set_state(key, St.photo.state)
    await feed(5, "💱 نرخ ارز", 1)   # ادمین: state پاک میشه
    await feed(6, "💱 نرخ ارز", 2)   # غیرادمین: دست نمی‌خوره
    print(log)
    assert log == ["rates", "photo-prompt"]
    print("MENU RESET OK")
asyncio.run(main())
