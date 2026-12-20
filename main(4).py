#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""BLACK RANDOM — Telegram giveaway bot. Python 3.9+, standard library only."""
import os, sys, json, sqlite3, time, secrets, logging, re, html
from pathlib import Path
from urllib.request import Request, urlopen
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from datetime import datetime, timezone

ADMIN_ID = 1681939493
BASE = Path(__file__).resolve().parent
CREATE='Создать конкурс 🎲'; MINE='Мои конкурсы 🗃️'; CHANNELS='Мои каналы/чаты 📂'; SUPPORT='Служба поддержки 💬'
MENU={'keyboard':[[{'text':CREATE},{'text':MINE}],[{'text':CHANNELS},{'text':SUPPORT}]],'resize_keyboard':True,'is_persistent':True}
class APIError(Exception):
    def __init__(self, code, message, retry_after=0): self.code=code; self.retry_after=retry_after; super().__init__(message)
class Telegram:
    def __init__(self, token): self.token=token
    def call(self, method, **data):
        req=Request(f'https://api.telegram.org/bot{self.token}/{method}',json.dumps(data,ensure_ascii=False).encode(),{'Content-Type':'application/json'})
        try:
            with urlopen(req, timeout=45) as r: result=json.load(r)
        except HTTPError as e:
            try: result=json.load(e)
            except Exception: raise APIError(e.code,'HTTP '+str(e.code)) from None
        except (URLError,TimeoutError,OSError): raise APIError(0,'Ошибка соединения с Telegram') from None
        if not result.get('ok'): raise APIError(result.get('error_code',0),result.get('description','Ошибка Telegram'),result.get('parameters',{}).get('retry_after',0))
        return result['result']

def btn(text, data=None, url=None, style=None, icon=None):
    b={'text':text}; b.update({'url':url} if url else {'callback_data':data})
    if style: b['style']=style
    if icon: b['icon_custom_emoji_id']=icon
    return b

def kb(*rows): return {'inline_keyboard':list(rows)}
def cancel(): return kb([btn('✖️ Отмена','cancel')])
def esc(s): return html.escape(str(s))
def stamp(t): return datetime.fromtimestamp(t,timezone.utc).strftime('%d.%m.%Y %H:%M UTC')
def short(s,n=55): return ' '.join(s.split())[:n] or 'Медиа-конкурс'
def pack_message(m):
    text=m.get('text',m.get('caption','')); entities=m.get('entities',m.get('caption_entities',[]))
    obj={'text':text,'entities':entities}
    for key in ('photo','video','animation'):
        if key in m:
            obj['type']=key; obj['file_id']=(m[key][-1] if key=='photo' else m[key])['file_id']; break
    return obj

class Bot:
    def __init__(self, api, path):
        self.api=api; self.data_dir=Path(path).resolve().parent; self.db=sqlite3.connect(path); self.db.row_factory=sqlite3.Row
        self.db.executescript('''
        PRAGMA journal_mode=WAL;
        CREATE TABLE IF NOT EXISTS states(uid INTEGER PRIMARY KEY, data TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS channels(uid INTEGER, chat INTEGER, title TEXT, username TEXT, PRIMARY KEY(uid,chat));
        CREATE TABLE IF NOT EXISTS contests(id INTEGER PRIMARY KEY AUTOINCREMENT, owner INTEGER, data TEXT, chat INTEGER, title TEXT, end INTEGER, winners INTEGER, status TEXT, post INTEGER, result TEXT, announced INTEGER DEFAULT 0);
        CREATE TABLE IF NOT EXISTS entries(cid INTEGER, uid INTEGER, name TEXT, joined INTEGER, PRIMARY KEY(cid,uid));
        CREATE TABLE IF NOT EXISTS settings(k TEXT PRIMARY KEY, v TEXT);
        CREATE TABLE IF NOT EXISTS notices(cid INTEGER, uid INTEGER, PRIMARY KEY(cid,uid));
        CREATE TABLE IF NOT EXISTS people(uid INTEGER PRIMARY KEY, name TEXT);
        CREATE TABLE IF NOT EXISTS news_subs(uid INTEGER PRIMARY KEY);
        CREATE TABLE IF NOT EXISTS broadcasts(id INTEGER PRIMARY KEY AUTOINCREMENT, owner INTEGER, source_mid INTEGER, created INTEGER, status TEXT);
        CREATE TABLE IF NOT EXISTS broadcast_targets(bid INTEGER, uid INTEGER, status TEXT, PRIMARY KEY(bid,uid));
        CREATE TABLE IF NOT EXISTS manual_picks(cid INTEGER, uid INTEGER, PRIMARY KEY(cid,uid));
        CREATE INDEX IF NOT EXISTS entries_contest ON entries(cid,joined,uid);
        CREATE INDEX IF NOT EXISTS broadcast_queue ON broadcast_targets(bid,status,uid);
        UPDATE broadcast_targets SET status='unknown' WHERE status='sending';
        '''); self.db.commit(); self.me={'id':0,'username':'test_bot'}; self.last_tick=0
        if 'cid' not in {row[1] for row in self.q('PRAGMA table_info(broadcasts)')}:
            with self.db:
                self.q('ALTER TABLE broadcasts ADD COLUMN cid INTEGER')
        if not self.setting('notices_v2'):
            self.q("INSERT OR IGNORE INTO notices SELECT e.cid,e.uid FROM entries e JOIN contests c ON c.id=e.cid WHERE c.status IN ('finished','cancelled')")
            self.set_setting('notices_v2','1')
        self.icons={}
        config=BASE/'premium_emoji.json'
        if config.exists():
            try: self.icons={k:str(v) for k,v in json.loads(config.read_text(encoding='utf-8-sig')).items() if str(v).isdigit()}
            except (ValueError,OSError,AttributeError): logging.warning('Проверь premium_emoji.json')
    def q(self,sql,*args): return self.db.execute(sql,args)
    def state(self,u):
        r=self.q('SELECT data FROM states WHERE uid=?',u).fetchone(); return json.loads(r[0]) if r else None
    def save(self,u,s):
        self.q('INSERT OR REPLACE INTO states VALUES (?,?)',u,json.dumps(s,ensure_ascii=False)); self.db.commit()
    def clear(self,u): self.q('DELETE FROM states WHERE uid=?',u); self.db.commit()
    def setting(self,k,default=None):
        r=self.q('SELECT v FROM settings WHERE k=?',k).fetchone(); return r[0] if r else default
    def set_setting(self,k,v): self.q('INSERT OR REPLACE INTO settings VALUES (?,?)',k,str(v)); self.db.commit()
    def send(self,u,text,markup=None,**extra):
        params={'chat_id':u,'text':text,'parse_mode':'HTML',**extra}
        if markup:
            markup=json.loads(json.dumps(markup))
            for row in markup.get('keyboard',markup.get('inline_keyboard',[])):
                for b in row:
                    if b.get('text') in self.icons: b['icon_custom_emoji_id']=self.icons[b['text']]
            params['reply_markup']=markup
        try: return self.api.call('sendMessage',**params)
        except APIError as e:
            # Old clients/permissions: retry only if Telegram explicitly rejected the request.
            if e.code!=400 or not markup: raise
            changed=False
            for row in markup.get('keyboard',markup.get('inline_keyboard',[])):
                for b in row:
                    for key in ('icon_custom_emoji_id','style'):
                        if key in b: b.pop(key); changed=True
            if not changed: raise
            return self.api.call('sendMessage',**params)
    def remember(self,p):
        self.q('INSERT OR REPLACE INTO people VALUES (?,?)',p['id'],p.get('first_name','друг')); self.db.commit()
    def main_keys(self,u=None):
        rows=[[btn('🏆 Создать розыгрыш','create',style='success')],[btn('🎟️ Мои участия','participations',style='primary')],[btn('🗃️ Мои конкурсы','mine',style='primary')],[btn('❓ Как участвовать','how',style='primary')],[btn('🔔 Новости','news:menu')]]
        if u is not None and self.is_admin(u): rows.append([btn('⚙️ Админ-панель','adm:home',style='primary')])
        return kb(*rows)
    def back(self,label='‹ Назад'):
        return kb([btn(label,'home')])
    def home(self,u):
        r=self.q('SELECT name FROM people WHERE uid=?',u).fetchone(); name=esc(r[0] if r else 'друг')
        # Remove the old persistent reply keyboard when upgrading from the previous release.
        if not self.setting('keyboard_v2:'+str(u)):
            self.send(u,'👋 Добро пожаловать!',{'remove_keyboard':True})
            self.set_setting('keyboard_v2:'+str(u),'1')
        self.send(u,f'<b>🏆 РОЗЫГРЫШИ И ПОДАРКИ</b>\n\nПривет, <b>{name}</b>! Добро пожаловать.\n\n<b>🎟️ Твой билет — в один шаг</b>\nОткрой ссылку организатора — бот зарегистрирует тебя. Если есть спонсоры, сначала подпишись и нажми «Проверить подписку».\n\n<b>⭐ Результаты придут сюда</b>\nВсе твои участия собраны в меню ниже.',self.main_keys(u))
    def how(self,u):
        self.send(u,'<b>🎁 Как участвовать</b>\n\n1. Открой ссылку на розыгрыш от организатора.\n2. Выполни условия участия и получи номер билета.\n3. Дождись итогов — бот пришлёт сообщение.\n\nПолучение подарка зависит от условий выбранного розыгрыша.',self.back())
    def participations(self,u,page=0):
        page=max(0,page); rows=self.q('SELECT e.rowid AS ticket,c.* FROM entries e JOIN contests c ON c.id=e.cid WHERE e.uid=? ORDER BY e.joined DESC,e.rowid DESC LIMIT 9 OFFSET ?',u,page*8).fetchall()
        labels={'active':'Активен','finished':'Завершён','cancelled':'Отменён','publishing':'Ожидает публикации'}
        lines=['<b>🎟️ Мои участия</b>']
        for r in rows[:8]:
            lines.append(f'<b>{esc(short(r["title"],100))}</b>\nБилет #{r["ticket"]+10000} · {labels.get(r["status"],r["status"])}')
        if not rows: lines.append('У тебя пока нет участий. Открой ссылку организатора, чтобы получить билет.')
        nav=[]
        if page: nav.append(btn('‹ Ранее',f'parts:{page-1}'))
        if len(rows)>8: nav.append(btn('Далее ›',f'parts:{page+1}'))
        keys=([nav] if nav else [])+[[btn('‹ Главное меню','home')]]
        self.send(u,'\n\n'.join(lines),kb(*keys))
    def create_menu(self,u):
        self.send(u,'<b>🏆 Создание розыгрышей</b>\n\nСоздавай свои конкурсы и управляй ими.\nВыбери действие:',kb([btn('🎲 Создать розыгрыш','new',style='success')],[btn('🗃️ Мои розыгрыши','mine',style='primary')],[btn('📂 Мои каналы/чаты','channels',style='primary')],[btn('💬 Поддержка','support')],[btn('‹ Назад','home')]))
    def rights(self,u,c):
        info=self.api.call('getChat',chat_id=c)
        if info['type'] not in ('channel','group','supergroup'): raise ValueError('Нужен канал или группа.')
        c=info['id']; owner=self.api.call('getChatMember',chat_id=c,user_id=u); bot=self.api.call('getChatMember',chat_id=c,user_id=self.me['id'])
        if owner['status'] not in ('creator','administrator'): raise ValueError('Ты должен быть администратором канала.')
        if bot['status'] not in ('creator','administrator') or (info['type']=='channel' and bot['status']!='creator' and not bot.get('can_post_messages')): raise ValueError('Добавь бота администратором с правом публикации.')
        return info
    def channels(self,u):
        rows=self.q('SELECT * FROM channels WHERE uid=? ORDER BY title',u).fetchall()
        keys=[[btn('➕ Добавить новый канал','add',style='primary')]]+[[btn('📂 '+short(r['title']),f'ch:{r["chat"]}')] for r in rows[:80]]
        self.send(u,'<b>📂 Твои каналы и чаты</b>\n\n'+('Выбери канал для управления.' if rows else 'Добавь первый канал.'),kb(*keys,[btn('‹ Назад','create')]))
    def mine(self,u,page=0):
        page=max(0,page); size=10
        total=self.q('SELECT COUNT(*) FROM contests WHERE owner=?',u).fetchone()[0]
        page=min(page,max(0,(total-1)//size))
        rows=self.q('SELECT * FROM contests WHERE owner=? ORDER BY id DESC LIMIT ? OFFSET ?',u,size,page*size).fetchall()
        keys=[]
        for r in rows:
            mark={'active':'🟢','finished':'🔵','cancelled':'⚫','publishing':'🟡'}.get(r['status'],'🟡')
            keys.append([btn(f'{mark} #{r["id"]} {short(r["title"],33)} · {self.count(r["id"])} 👥',f'lot:{r["id"]}')])
        nav=[]
        if page: nav.append(btn('‹ Назад',f'minepage:{page-1}'))
        if (page+1)*size<total: nav.append(btn('Далее ›',f'minepage:{page+1}'))
        if nav: keys.append(nav)
        self.send(u,f'<b>🎁 Мои конкурсы</b>\n\n📊 Всего: {total}\n📄 Страница {page+1} из {max(1,(total+size-1)//size)}\nВыбери конкурс для управления.' if total else '<b>🎁 Мои конкурсы</b>\n\nПока нет конкурсов.',kb(*keys,[btn('🎲 Создать розыгрыш','new',style='success')],[btn('‹ Назад','create')]))
    def create(self,u):
        self.save(u,{'step':'content','items':[]}); self.send(u,'<b>🎲 Создание конкурса</b>\n\n✍️ Отправь текст розыгрыша.\n🖼️ Можно добавить до 10 фото или видео либо одну GIF.\n✨ Разметка и Premium-эмодзи сохраняются.\n\nНажми «Далее», когда всё готово.',kb([btn('➡️ Далее','content_done',style='primary')],[btn('✖️ Отмена','cancel')]))
    def pick_channel(self,u,s):
        rows=self.q('SELECT * FROM channels WHERE uid=? ORDER BY title',u).fetchall()
        s['step']='channel'; self.save(u,s)
        keys=[[btn('📣 '+short(r['title']),f'choose:{r["chat"]}')] for r in rows[:80]]
        self.send(u,'<b>📣 Куда опубликовать?</b>\n\n'+('Выбери канал или чат.' if rows else 'Сначала добавь канал.'),kb(*keys,[btn('➕ Добавить канал','add_draft')],[btn('✖️ Отмена','cancel')]))
    def add_prompt(self,u,draft=False):
        s=self.state(u) if draft else {}; s=s or {}; s['step']='add_draft' if draft else 'add'; self.save(u,s)
        self.send(u,'<b>➕ Новый канал</b>\n\n👑 Добавь бота администратором.\n🔗 Пришли @username, ссылку t.me/username, ID или перешли пост из канала.',cancel())
    def get_contest(self,c): return self.q('SELECT * FROM contests WHERE id=?',c).fetchone()
    def count(self,c): return self.q('SELECT COUNT(*) FROM entries WHERE cid=?',c).fetchone()[0]
    def link(self,c): return f'https://t.me/{self.me["username"]}?start=join_{c}'
    def manual_mode(self,r):
        return json.loads(r['data'] or '{}').get('draw_mode')=='manual'
    def mode_label(self,r):
        return '👑 Выбор администратора (не случайный)' if self.manual_mode(r) else '🎲 Случайный выбор'
    def join_keyboard(self,c):
        r=self.get_contest(c)
        suffix=' · Выбор вручную' if r and self.manual_mode(r) else ''
        return kb([btn(f'🎁 Участвовать · {self.count(c)}{suffix}',url=self.link(c),style='success')])
    def payload(self,u,s,preview=False):
        items=s['items']; media=[x for x in items if 'type' in x]; texts=[x for x in items if 'type' not in x]; c=s.get('cid')
        markup=self.join_keyboard(c) if c else None
        def call(method, **params):
            # Preserve formatting exactly; reject unsupported posts rather than silently alter them.
            return self.api.call(method,chat_id=u,**params)
        if not media:
            x=texts[0]; return call('sendMessage',text=x['text'],entities=x['entities'],**({'reply_markup':markup} if markup else {}))['message_id']
        if len(media)==1 and not texts:
            x=media[0]; method={'photo':'sendPhoto','video':'sendVideo','animation':'sendAnimation'}[x['type']]
            return call(method,**{x['type']:x['file_id']},caption=x['text'],caption_entities=x['entities'],**({'reply_markup':markup} if markup else {}))['message_id']
        if len(media)>1:
            call('sendMediaGroup',media=[{'type':x['type'],'media':x['file_id'],'caption':x['text'],'caption_entities':x['entities']} for x in media])
        else:
            x=media[0]; call({'photo':'sendPhoto','video':'sendVideo','animation':'sendAnimation'}[x['type']],**{x['type']:x['file_id']},caption=x['text'],caption_entities=x['entities'])
        if texts:
            x=texts[0]; return call('sendMessage',text=x['text'],entities=x['entities'],**({'reply_markup':markup} if markup else {}))['message_id']
        return self.send(u,'🎁 <b>Участвуй в розыгрыше!</b>',markup)['message_id']
    def choose_mode(self,u,s):
        if not self.is_admin(u):
            s['draw_mode']='random'
            return self.preview(u,s)
        s['step']='mode'; self.save(u,s)
        self.send(u,'<b>🏆 Как выбрать победителей?</b>\n\n🎲 Случайно — бот сам подведёт итоги.\n👑 Вручную — администратор бота выберет победителей из списка после окончания приёма заявок. Этот способ будет виден всем участникам.',kb([btn('🎲 Случайный выбор','mode:random',style='primary')],[btn('👑 Выбор администратора','mode:manual',style='success')],[btn('✖️ Отмена','cancel')]))
    def preview(self,u,s):
        self.payload(u,s,True); s['step']='confirm'; self.save(u,s)
        self.send(u,f'<b>👀 Предпросмотр</b>\n\n🏆 Победителей: {s["winners"]}\n🎯 Способ: {"выбор администратора (не случайный)" if s.get("draw_mode")=="manual" else "случайный выбор"}\n⏱️ Приём заявок: {s["minutes"]} мин. после публикации.\n🔒 Участники должны состоять в канале или чате.',kb([btn('🚀 Опубликовать','publish',style='success')],[btn('🔄 Заново','new'),btn('✖️ Отмена','cancel')]))
    def publish(self,u,s):
        if s.get('step')!='confirm': return
        if s.get('draw_mode')=='manual' and not self.is_admin(u):
            return self.choose_mode(u,s)
        if s.get('draw_mode') not in ('manual','random'): return self.choose_mode(u,s)
        self.rights(u,s['chat'])
        for channel in s.get('sponsors',[]): self.rights(u,channel)
        title=next((x['text'] for x in s['items'] if x['text']),'Медиа-конкурс')
        cid=self.q('INSERT INTO contests(owner,data,chat,title,end,winners,status) VALUES(?,?,?,?,?,?,?)',u,json.dumps(s,ensure_ascii=False),s['chat'],short(title,100),int(time.time())+s['minutes']*60,s['winners'],'publishing').lastrowid
        self.clear(u); self.db.commit(); s['cid']=cid
        try:
            if s.get('draw_mode')=='manual':
                self.send(s['chat'],f'<b>👑 Условия конкурса #{cid}</b>\nПобедителей выбирает администратор бота вручную, не случайным образом. Приём заявок до {stamp(self.get_contest(cid)["end"])}.')
            post=self.payload(s['chat'],s)
        except APIError:
            self.send(u,f'⚠️ Публикация #{cid} не подтверждена. Проверь канал перед повторным созданием. Если Telegram отклонил Premium-эмодзи, используй обычные.'); return
        self.q('UPDATE contests SET post=?,status=? WHERE id=?',post,'active',cid); self.db.commit()
        self.send(u,f'<b>✅ Конкурс опубликован!</b>\n\n🎁 /mylot{cid}\n⏰ {stamp(self.get_contest(cid)["end"])}',kb([btn('📊 Управление',f'lot:{cid}')]))
    def lot(self,u,c):
        r=self.get_contest(c)
        if not r or r['owner']!=u: return self.send(u,'🔒 Конкурс не найден.')
        labels={'active':'🟢 Активен','finished':'🔵 Завершён','cancelled':'⚫ Отменён','publishing':'🟡 Публикация не подтверждена'}
        status=labels[r['status']]
        if r['status']=='active' and r['end']<=time.time(): status='🟠 Приём заявок завершён'
        text=f'<b>🎁 Управление конкурсом #{c}</b>\n\n{esc(r["title"])}\n\n{status}\n👥 Участников: {self.count(c)}\n🏆 Победителей: {r["winners"]}\n{self.mode_label(r)}\n⏰ Приём до: {stamp(r["end"])}'
        keys=[[btn('👥 Список участников',f'plist:{c}:0',style='primary')],[btn('🔄 Обновить',f'lot:{c}')]]
        if self.is_admin(u): keys.append([btn('⚙️ Админка конкурса',f'adm:contest:{c}')])
        if r['status']=='active':
            if self.manual_mode(r):
                if self.is_admin(u): keys.append([btn('👑 Выбрать победителей',f'picklist:{c}:0',style='success')])
            else: keys.append([btn('🎲 Случайные итоги',f'askdraw:{c}',style='success')])
            keys.extend([[btn('🔗 Ссылка участия',url=self.link(c))],[btn('🛑 Отменить конкурс',f'askstop:{c}',style='danger')]])
        if r['status']=='finished':
            text+='\n\n'+self.results(r,limit=20)
            if not r['announced']: keys.append([btn('📣 Повторить публикацию итогов',f'result:{c}')])
        self.send(u,text,kb(*keys,[btn('🗃️ Мои конкурсы','mine')]))
    def participant_list(self,u,c,page=0,select=False):
        r=self.get_contest(c)
        if not r or not (self.is_admin(u) or (not select and r['owner']==u)): return self.send(u,'🔒 Нет доступа.')
        if select and (r['status']!='active' or not self.manual_mode(r)):
            return self.send(u,'🔒 Ручной выбор доступен только для конкурсов с объявленным ручным режимом.')
        size=10; total=self.count(c); page=max(0,min(page,max(0,(total-1)//size)))
        rows=self.q('SELECT rowid AS ticket,uid,name FROM entries WHERE cid=? ORDER BY joined,uid LIMIT ? OFFSET ?',c,size,page*size).fetchall()
        selected={x[0] for x in self.q('SELECT uid FROM manual_picks WHERE cid=?',c)} if select else set()
        lines=[f'<b>{"👑 Выбор победителей" if select else "👥 Участники"} · #{c}</b>',f'🎟️ Всего: {total} | Страница {page+1}/{max(1,(total+size-1)//size)}']
        if select: lines.append(f'✅ Выбрано: {len(selected)}/{r["winners"]}\nНажми на участника, чтобы выбрать или снять отметку. Публикация после закрытия заявок.')
        keys=[]
        for x in rows:
            mark='✅' if x['uid'] in selected else '👤'
            lines.append(f'{mark} {esc(short(x["name"],45))} · билет #{x["ticket"]+10000}\nID: <code>{x["uid"]}</code>')
            if select: keys.append([btn(f'{mark} {short(x["name"],28)} · #{x["ticket"]+10000}',f'pick:{c}:{x["uid"]}:{page}',style='success' if x['uid'] in selected else None)])
        if not rows: lines.append('Пока нет участников.')
        prefix='picklist' if select else 'plist'; nav=[]
        if page: nav.append(btn('‹ Назад',f'{prefix}:{c}:{page-1}'))
        if (page+1)*size<total: nav.append(btn('Далее ›',f'{prefix}:{c}:{page+1}'))
        if nav: keys.append(nav)
        if select and selected: keys.append([btn('👀 Проверить выбранных',f'pickreview:{c}',style='primary')])
        keys.extend([[btn('🔄 Обновить',f'{prefix}:{c}:{page}')],[btn('‹ Управление',f'adm:contest:{c}' if self.is_admin(u) else f'lot:{c}')]])
        self.send(u,'\n\n'.join(lines),kb(*keys))
    def pick_toggle(self,u,c,uid,page):
        r=self.get_contest(c)
        if not r or not self.is_admin(u) or r['status']!='active' or not self.manual_mode(r): return self.send(u,'🔒 Нет доступа.')
        if not self.q('SELECT 1 FROM entries WHERE cid=? AND uid=?',c,uid).fetchone(): return self.send(u,'❗ Участник не найден.')
        if self.q('SELECT 1 FROM manual_picks WHERE cid=? AND uid=?',c,uid).fetchone():
            self.q('DELETE FROM manual_picks WHERE cid=? AND uid=?',c,uid)
        elif self.q('SELECT COUNT(*) FROM manual_picks WHERE cid=?',c).fetchone()[0]<r['winners']:
            self.q('INSERT INTO manual_picks VALUES (?,?)',c,uid)
        else: return self.send(u,'⚠️ Лимит победителей достигнут. Сними отметку с другого участника.',kb([btn('‹ К списку',f'picklist:{c}:{page}')]))
        self.db.commit(); return self.participant_list(u,c,page,True)
    def chosen_rows(self,c):
        return self.q('SELECT e.uid,e.name,e.rowid AS ticket FROM manual_picks p JOIN entries e ON e.cid=p.cid AND e.uid=p.uid WHERE p.cid=? ORDER BY p.rowid',c).fetchall()
    def pick_review(self,u,c):
        r=self.get_contest(c)
        if not r or not self.is_admin(u) or r['status']!='active' or not self.manual_mode(r): return self.send(u,'🔒 Нет доступа.')
        rows=self.chosen_rows(c); ready=r['end']<=time.time()
        lines=[f'<b>👑 Выбранные победители · #{c}</b>',f'✅ {len(rows)} из {r["winners"]}']
        lines.extend(f'{i}. {esc(short(x["name"],18))} · #{x["ticket"]+10000}' for i,x in enumerate(rows[:30],1))
        if len(rows)>30: lines.append(f'И ещё {len(rows)-30}. Все отмеченные будут учтены.')
        lines.append('После подтверждения результаты изменить нельзя.' if ready else 'Публикация станет доступна после окончания приёма заявок.')
        keys=[]
        if ready and rows:
            nonce=secrets.token_hex(6); self.save(u,{'step':'manual_confirm','cid':c,'nonce':nonce,'selected':[x['uid'] for x in rows]})
            keys.append([btn('🏆 Опубликовать ручные итоги',f'pickfinal:{c}:{nonce}',style='success')])
        self.send(u,'\n\n'.join(lines),kb(*keys,[btn('‹ Изменить выбор',f'picklist:{c}:0')],[btn('‹ Управление',f'adm:contest:{c}' if self.is_admin(u) else f'lot:{c}')]))
    def pick_final(self,u,c,nonce):
        r=self.get_contest(c); s=self.state(u)
        if not r or not self.is_admin(u) or r['status']!='active' or not self.manual_mode(r) or r['end']>time.time(): return self.send(u,'🔒 Итоги пока недоступны.')
        rows=self.chosen_rows(c)
        if not s or s.get('step')!='manual_confirm' or s.get('cid')!=c or s.get('nonce')!=nonce or s.get('selected')!=[x['uid'] for x in rows]: return self.send(u,'⌛ Подтверждение устарело.',kb([btn('👀 Проверить выбор',f'pickreview:{c}')]))
        if not 1<=len(rows)<=r['winners']: return self.send(u,'❗ Проверь число победителей.')
        self.rights(r['owner'],r['chat'])
        for x in rows:
            if not all(self.member(ch,x['uid']) for ch in self.required(r)):
                return self.send(u,f'⚠️ Билет #{x["ticket"]+10000} больше не соответствует условиям подписки. Измени выбор.',kb([btn('‹ К списку',f'picklist:{c}:0')]))
        with self.db:
            self.q('UPDATE contests SET status=?,result=? WHERE id=? AND status=?','finished',json.dumps([{'uid':x['uid'],'name':x['name']} for x in rows],ensure_ascii=False),c,'active')
            self.q('DELETE FROM states WHERE uid=?',u)
        try: self.announce(self.get_contest(c))
        except APIError: self.send(u,'⚠️ Итоги сохранены. Публикация будет повторена.')
        return self.admin_contest(u,c)
    def sponsors_menu(self,u,s):
        s['step']='sponsors'; self.save(u,s)
        rows=self.q('SELECT * FROM channels WHERE uid=? AND chat<>? ORDER BY title',u,s['chat']).fetchall()
        selected=s.get('sponsors',[])
        keys=[[btn(('✅ ' if r['chat'] in selected else '➕ ')+short(r['title']),f'sponsor:{r["chat"]}')] for r in rows[:30]]
        self.send(u,'<b>🤝 Каналы спонсоров</b>\n\nВыбери дополнительные обязательные подписки или нажми «Далее».',kb(*keys,[btn('➡️ Далее','sponsors_done',style='primary')],[btn('‹ Отмена','cancel')]))
    def required(self,r):
        return list(dict.fromkeys([r['chat']]+json.loads(r['data'] or '{}').get('sponsors',[])))
    def member(self,c,u):
        r=self.api.call('getChatMember',chat_id=c,user_id=u); return r['status'] in ('creator','administrator','member') or (r['status']=='restricted' and r.get('is_member',False))
    def join(self,u,c,person):
        r=self.get_contest(c)
        if not r or r['status']!='active' or r['end']<=time.time(): return self.send(u,'⌛ Розыгрыш завершён или недоступен.',self.back())
        if person.get('is_bot') or u==r['owner']: return self.send(u,'🔒 Организатор и боты не участвуют.')
        missing=[channel for channel in self.required(r) if not self.member(channel,u)]
        if missing:
            keys=[]; names=[]
            for channel in missing:
                info=self.api.call('getChat',chat_id=channel); url=('https://t.me/'+info['username']) if info.get('username') else info.get('invite_link')
                name=short(info.get('title','Канал')); names.append('🔒 '+esc(name))
                if url: keys.append([btn('📣 '+name,url=url)])
            keys.append([btn('✅ Проверить подписку',f'join:{c}',style='success')])
            return self.send(u,'<b>🤝 Подпишись на каналы</b>\n\n'+'\n'.join(names)+'\n\nЗатем нажми «Проверить подписку». Если ссылки нет, попроси её у организатора.',kb(*keys))
        name=person.get('first_name','Участник')+(' '+person['last_name'] if person.get('last_name') else '')
        added=self.q('INSERT OR IGNORE INTO entries VALUES (?,?,?,?)',c,u,name,int(time.time())).rowcount; self.db.commit()
        ticket=self.q('SELECT rowid FROM entries WHERE cid=? AND uid=?',c,u).fetchone()[0]+10000
        self.send(u,('<b>🎟️ Билет получен!</b>' if added else '<b>🎟️ Ты уже участвуешь!</b>')+f'\n\n<b>{esc(short(r["title"],100))}</b>\nТвой билет: <code>#{ticket}</code>\n{self.mode_label(r)}\n⏰ Приём до: {stamp(r["end"])}',kb([btn('🎟️ Мои участия','participations',style='primary')],[btn('‹ Главное меню','home')]))
        if r['post']:
            try: self.api.call('editMessageReplyMarkup',chat_id=r['chat'],message_id=r['post'],reply_markup=self.join_keyboard(c))
            except APIError: pass
    def results(self,r,limit=100,offset=0):
        winners=json.loads(r['result'] or '[]'); portion=winners[offset:offset+limit]
        return '<b>🏆 Итоги конкурса #'+str(r['id'])+'</b>\n'+self.mode_label(r)+'\n\n'+('\n'.join(f'🎖️ {i}. {esc(short(x["name"],24))} (ID: <code>{x["uid"]}</code>)' for i,x in enumerate(portion,offset+1)) if winners else '😔 Нет подходящих участников.')+('\n📣 Остальные победители — в следующей части итогов.' if offset+limit<len(winners) else '')
    def send_results(self,target,r):
        n=len(json.loads(r['result'] or '[]'))
        for start in range(0,max(n,1),20): self.send(target,self.results(r,20,start))
    def announce(self,r):
        if r['announced']: return
        self.send_results(r['chat'],r); self.q('UPDATE contests SET announced=1 WHERE id=?',r['id']); self.db.commit()
        try: self.api.call('editMessageReplyMarkup',chat_id=r['chat'],message_id=r['post'],reply_markup=kb([btn('🏁 Конкурс завершён','closed')]))
        except APIError: pass
    def draw(self,c):
        r=self.get_contest(c)
        if not r or r['status']!='active' or self.manual_mode(r): return
        entries=self.q('SELECT uid,name FROM entries WHERE cid=?',c).fetchall(); valid=[]
        # Sample in random order; skip only users who actually left, not API failures.
        pool=list(entries); secrets.SystemRandom().shuffle(pool)
        for p in pool:
            if all(self.member(ch,p['uid']) for ch in self.required(r)): valid.append(dict(p))
            if len(valid)>=r['winners']: break
        self.q('UPDATE contests SET status=?,result=? WHERE id=?','finished',json.dumps(valid,ensure_ascii=False),c); self.db.commit()
        self.announce(self.get_contest(c))
        try: self.send_results(r['owner'],self.get_contest(c))
        except APIError: pass
    def tick(self):
        if time.monotonic()-self.last_tick<15: return
        self.last_tick=time.monotonic()
        for r in self.q("SELECT id FROM contests WHERE status='active' AND end<=? AND COALESCE(json_extract(data,'$.draw_mode'),'random')<>'manual' ORDER BY end LIMIT 5",int(time.time())).fetchall():
            try: self.draw(r['id'])
            except APIError as e: logging.warning('Итоги #%s отложены: %s',r['id'],e.code)
        for r in self.q("SELECT * FROM contests c WHERE status='active' AND end<=? AND json_extract(data,'$.draw_mode')='manual' AND NOT EXISTS (SELECT 1 FROM settings s WHERE s.k='manual_closed:'||c.id) ORDER BY end LIMIT 5",int(time.time())).fetchall():
            try:
                self.send(ADMIN_ID,f'⏰ Приём заявок на конкурс #{r["id"]} завершён. Выбери победителей.',kb([btn('👑 Выбрать победителей',f'picklist:{r["id"]}:0',style='success')]))
            except APIError as e:
                if e.code not in (400,403): continue
            self.set_setting('manual_closed:'+str(r['id']),'1')
            try: self.api.call('editMessageReplyMarkup',chat_id=r['chat'],message_id=r['post'],reply_markup=kb([btn('⌛ Приём закрыт · ручные итоги','closed')]))
            except APIError: pass
        self.notify_participants()
        for r in self.q("SELECT * FROM contests WHERE status='finished' AND announced=0 LIMIT 5").fetchall():
            try: self.announce(r)
            except APIError: pass
    def notify_participants(self):
        rows=self.q("SELECT e.uid,e.cid,e.rowid AS ticket,c.title,c.status,c.result,c.data FROM entries e JOIN contests c ON c.id=e.cid LEFT JOIN notices n ON n.cid=e.cid AND n.uid=e.uid WHERE c.status IN ('finished','cancelled') AND n.uid IS NULL ORDER BY e.cid,e.uid LIMIT 20").fetchall()
        for r in rows:
            winner=any(x['uid']==r['uid'] for x in json.loads(r['result'] or '[]'))
            title='🚫 Розыгрыш отменён' if r['status']=='cancelled' else ('🏆 Ты среди победителей!' if winner else '⭐ Розыгрыш завершён')
            detail='Розыгрыш отменён.' if r['status']=='cancelled' else ('Проверь условия получения приза в публикации организатора. Не отправляй коды или оплату за получение приза.' if winner else 'В этот раз твой билет не выиграл.')
            try: self.send(r['uid'],f'<b>{title}</b>\n\n{esc(r["title"])}\nБилет #{r["ticket"]+10000}\n{self.mode_label(r)}\n\n{detail}',kb([btn('🎟️ Мои участия','participations',style='primary')]))
            except APIError as e:
                if e.code not in (400,403): continue
            self.q('INSERT OR IGNORE INTO notices VALUES (?,?)',r['cid'],r['uid']); self.db.commit()
    def support(self,u): self.send(u,f'<b>💬 Служба поддержки</b>\n\n🤖 @{esc(self.me["username"])}\n🔐 Не передавай пароли, коды и токены.\n🎁 Участие в конкурсах бесплатно.\n\n<b>❓ Частые вопросы</b>',kb([btn('⚙️ Для админов','faq_admin'),btn('👤 Для участников','faq_user')],[btn('✨ Premium-эмодзи','premium')],[btn('‹ Назад','home')]))
    def admin_ids(self):
        return {ADMIN_ID}
    def is_admin(self,u): return u in self.admin_ids()
    def admin_back(self): return kb([btn('‹ Админ-панель','adm:home')])
    def news(self,u):
        enabled=bool(self.q('SELECT 1 FROM news_subs WHERE uid=?',u).fetchone())
        self.send(u,'<b>🔔 Новости бота</b>\n\n'+('🟢 Ты подписан на объявления.' if enabled else '⚪ Ты не подписан на объявления.')+'\nУведомления об итогах конкурсов приходят независимо от этой настройки.',kb([btn('🔕 Отписаться' if enabled else '🔔 Подписаться на новости','news:off' if enabled else 'news:on',style='danger' if enabled else 'success')],[btn('‹ Главное меню','home')]))
    def admin_home(self,u):
        if not self.is_admin(u):
            return self.send(u,'🔒 Нет доступа.')
        self.clear(u)
        users=self.q('SELECT COUNT(*) FROM people').fetchone()[0]
        active=self.q("SELECT COUNT(*) FROM contests WHERE status='active'").fetchone()[0]
        own=self.q('SELECT COUNT(*) FROM contests WHERE owner=?',u).fetchone()[0]
        subs=self.q('SELECT COUNT(*) FROM news_subs').fetchone()[0]
        self.send(u,f'<b>⚙️ BLACK RANDOM | Управление</b>\n\n👑 Администратор\n👥 Пользователей: {users}\n🟢 Активных конкурсов: {active}\n🎁 Моих конкурсов: {own}\n🔔 Подписчиков: {subs}',kb([btn('🎁 Мои конкурсы','mine',style='success')],[btn('🎲 Создать конкурс','new'),btn('📂 Каналы','channels')],[btn('📊 Статистика','adm:stats',style='primary'),btn('👥 Пользователи','adm:users:0')],[btn('📣 Подписчикам','adm:compose',style='success'),btn('📬 История','adm:history')],[btn('🗂 Все конкурсы','adm:contests:0')],[btn('🔄 Обновить','adm:home'),btn('‹ Главное меню','home')]))
    def admin_stats(self,u):
        total=self.q('SELECT COUNT(*) FROM people').fetchone()[0]
        subs=self.q('SELECT COUNT(*) FROM news_subs').fetchone()[0]
        active=self.q("SELECT COUNT(*) FROM contests WHERE status='active'").fetchone()[0]
        finished=self.q("SELECT COUNT(*) FROM contests WHERE status='finished'").fetchone()[0]
        entries=self.q('SELECT COUNT(*) FROM entries').fetchone()[0]
        channels=self.q('SELECT COUNT(DISTINCT chat) FROM channels').fetchone()[0]
        self.send(u,f'<b>📊 Статистика</b>\n\n👥 Пользователей: {total}\n🔔 Подписчиков новостей: {subs}\n🟢 Активных конкурсов: {active}\n🏁 Завершённых: {finished}\n🎟️ Билетов: {entries}\n📂 Каналов и чатов: {channels}',kb([btn('🔄 Обновить','adm:stats')],[btn('‹ Админ-панель','adm:home')]))
    def admin_page(self,u,kind,page):
        page=max(0,page); size=15; off=page*size
        if kind=='users':
            rows=self.q('SELECT uid,name,EXISTS(SELECT 1 FROM news_subs n WHERE n.uid=p.uid) AS sub FROM people p ORDER BY uid LIMIT ? OFFSET ?',size+1,off).fetchall()
            lines=[f'{"🔔" if r["sub"] else "👤"} {esc(short(r["name"],35))} — <code>{r["uid"]}</code>' for r in rows[:size]]; keys=[]; title='👥 Пользователи'
        else:
            rows=self.q('SELECT id,title,status FROM contests ORDER BY id DESC LIMIT ? OFFSET ?',size+1,off).fetchall()
            lines=[f'🎁 #{r["id"]} — {esc(short(r["title"],45))} ({esc(r["status"])})' for r in rows[:size]]; keys=[[btn('🎁 #'+str(r['id'])+' '+short(r['title'],30),f'adm:contest:{r["id"]}')] for r in rows[:size]]; title='🎁 Все конкурсы'
        nav=[]
        if page: nav.append(btn('‹ Пред. ',f'adm:{kind}:{page-1}'))
        if len(rows)>size: nav.append(btn('След. ›',f'adm:{kind}:{page+1}'))
        if nav: keys.append(nav)
        keys.append([btn('‹ Админ-панель','adm:home')]); self.send(u,f'<b>{title}</b> · {page+1}\n\n'+('\n'.join(lines) or 'Пока пусто.'),kb(*keys))
    def admin_contest(self,u,c):
        r=self.get_contest(c)
        if not r: return self.send(u,'❗ Конкурс не найден.',self.admin_back())
        text=f'<b>🎁 Конкурс #{c}</b>\n\n{esc(r["title"])}\n👤 Организатор: <code>{r["owner"]}</code>\n📊 Статус: {esc(r["status"])}\n🎟️ Участников: {self.count(c)}\n⏰ {stamp(r["end"])}'
        keys=[]
        text+='\n'+self.mode_label(r)
        if r['status']=='active':
            if self.manual_mode(r):
                keys.append([btn('👑 Выбрать победителей',f'picklist:{c}:0')])
            elif r['end']>time.time():
                keys.append([btn('👑 Перейти на ручной выбор',f'adm:change:{c}')])
        if self.count(c):
            keys.append([btn('📣 Рассылка участникам',f'adm:mail:{c}')])
        if r['status']=='finished': text+='\n\n'+self.results(r,limit=15)
        if r['owner']==u: keys.append([btn('⚙️ Управление своим конкурсом',f'lot:{c}',style='success')])
        if r['status']=='active': keys.append([btn('🛑 Отменить конкурс',f'adm:askstop:{c}',style='danger')])
        keys.append([btn('‹ Все конкурсы','adm:contests:0')]); self.send(u,text,kb(*keys))
    def broadcast_copy(self,target,source,message_id,cid=None):
        if cid is not None:
            return self.api.call('copyMessage',chat_id=target,from_chat_id=source,message_id=message_id)
        return self.api.call('copyMessage',chat_id=target,from_chat_id=source,message_id=message_id,reply_markup=kb([btn('🔕 Отписаться от новостей','news:off')]))
    def broadcast_input(self,u,m):
        if not self.is_admin(u): self.clear(u); return
        if m.get('media_group_id') or not any(k in m for k in ('text','photo','video','animation','document','audio','voice','sticker')):
            return self.send(u,'❗ Пришли одно сообщение: текст, фото, видео, GIF или файл. Альбомы не поддерживаются.',self.admin_back())
        state=self.state(u) or {}
        if state.get('step')!='admin_compose': return
        cid=state.get('cid')
        result=self.broadcast_copy(u,u,m['message_id'],cid)
        if cid is None:
            n=self.q('SELECT COUNT(*) FROM news_subs').fetchone()[0]
            audience='Подписчики новостей'
        else:
            contest=self.get_contest(cid)
            n=self.count(cid)
            if not contest or not n: return self.send(u,'Нет участников.',self.admin_back())
            audience=f'Только участники конкурса #{cid} · {esc(contest["title"])}'
        nonce=secrets.token_hex(6); self.save(u,{'step':'admin_confirm','cid':cid,'preview_id':result['message_id'],'nonce':nonce})
        self.send(u,f'<b>👀 Предпросмотр рассылки</b>\n\n🔔 Получателей сейчас: {n}\n📬 {audience}\nПодтверди отправку.',kb([btn('🚀 Запустить',f'adm:send:{nonce}',style='success')],[btn('✖️ Отмена','adm:home')]))
    def broadcast_start(self,u,nonce):
        s=self.state(u)
        if not self.is_admin(u) or not s or s.get('step')!='admin_confirm' or s.get('nonce')!=nonce: return self.send(u,'⌛ Предпросмотр устарел.',self.admin_back())
        if self.q("SELECT 1 FROM broadcasts WHERE status='running'").fetchone(): return self.send(u,'⏳ Уже идёт рассылка. Останови её или дождись окончания.',self.admin_back())
        cid=s.get('cid')
        if cid is not None and (not self.get_contest(cid) or not self.count(cid)):
            return self.send(u,'Нет участников.',self.admin_back())
        with self.db:
            bid=self.q("INSERT INTO broadcasts(owner,source_mid,created,status,cid) VALUES(?,?,?,'running',?)",u,s['preview_id'],int(time.time()),cid).lastrowid
            if cid is None:
                self.q("INSERT INTO broadcast_targets(bid,uid,status) SELECT ?,uid,'pending' FROM news_subs",bid)
            else:
                self.q("INSERT INTO broadcast_targets(bid,uid,status) SELECT ?,uid,'pending' FROM entries WHERE cid=?",bid,cid)
            self.q('DELETE FROM states WHERE uid=?',u)
        self.send(u,f'🚀 Рассылка #{bid} поставлена в очередь.',kb([btn('📊 Прогресс',f'adm:job:{bid}')],[btn('‹ Админ-панель','adm:home')]))
    def broadcast_status(self,u,bid):
        r=self.q('SELECT * FROM broadcasts WHERE id=?',bid).fetchone()
        if not r: return self.send(u,'❗ Рассылка не найдена.',self.admin_back())
        counts={x[0]:x[1] for x in self.q('SELECT status,COUNT(*) FROM broadcast_targets WHERE bid=? GROUP BY status',bid)}
        label={'running':'🟢 Идёт','done':'✅ Завершена','cancelled':'🛑 Остановлена'}[r['status']]
        scope=f'Конкурс #{r["cid"]}' if r['cid'] is not None else 'Подписчики новостей'
        self.send(u,f'<b>📣 Рассылка #{bid}</b>\n\n{scope}\n{label}\n👥 Всего: {sum(counts.values())}\n✅ Доставлено: {counts.get("sent",0)}\n⏳ В очереди: {counts.get("pending",0)}\n⚠️ Не доставлено: {counts.get("failed",0)}\n❔ Не подтверждено: {counts.get("unknown",0)+counts.get("sending",0)}\n⏭️ Пропущено: {counts.get("skipped",0)}',kb([btn('🔄 Обновить',f'adm:job:{bid}')],*([[btn('🛑 Остановить',f'adm:askcancel:{bid}',style='danger')]] if r['status']=='running' else []),[btn('‹ История','adm:history')]))
    def broadcast_pending(self):
        return bool(self.q("SELECT 1 FROM broadcasts WHERE status='running'").fetchone())
    def broadcast_tick(self):
        if time.time()<float(self.setting('broadcast_pause','0')): return
        r=self.q("SELECT * FROM broadcasts WHERE status='running' ORDER BY id LIMIT 1").fetchone()
        if not r: return
        bid=r['id']
        if not self.is_admin(r['owner']):
            with self.db:
                self.q("UPDATE broadcasts SET status='cancelled' WHERE id=?",bid)
                self.q("UPDATE broadcast_targets SET status='skipped' WHERE bid=? AND status='pending'",bid)
            return
        for x in self.q("SELECT uid FROM broadcast_targets WHERE bid=? AND status='pending' ORDER BY uid LIMIT 5",bid).fetchall():
            u=x['uid']
            eligible=(self.q('SELECT 1 FROM entries WHERE cid=? AND uid=?',r['cid'],u) if r['cid'] is not None else self.q('SELECT 1 FROM news_subs WHERE uid=?',u))
            if not eligible.fetchone():
                self.q("UPDATE broadcast_targets SET status='skipped' WHERE bid=? AND uid=?",bid,u); self.db.commit(); continue
            self.q("UPDATE broadcast_targets SET status='sending' WHERE bid=? AND uid=?",bid,u); self.db.commit()
            try: self.broadcast_copy(u,r['owner'],r['source_mid'],r['cid']); status='sent'
            except APIError as e:
                if e.code==429:
                    self.q("UPDATE broadcast_targets SET status='pending' WHERE bid=? AND uid=?",bid,u); self.set_setting('broadcast_pause',str(time.time()+max(2,e.retry_after or 30))); return
                status='unknown' if e.code==0 or e.code>=500 else 'failed'
                if e.code==403: self.q('DELETE FROM news_subs WHERE uid=?',u)
            self.q('UPDATE broadcast_targets SET status=? WHERE bid=? AND uid=?',status,bid,u); self.db.commit(); time.sleep(.15)
        if not self.q("SELECT 1 FROM broadcast_targets WHERE bid=? AND status='pending'",bid).fetchone():
            self.q("UPDATE broadcasts SET status='done' WHERE id=?",bid); self.db.commit()
            try: self.broadcast_status(r['owner'],bid)
            except APIError: pass
    def admin_callback(self,u,a):
        if not self.is_admin(u): return self.send(u,'🔒 Нет доступа.')
        parts=a.split(':'); op=parts[1]; arg=parts[2] if len(parts)>2 else ''
        if op=='home': return self.admin_home(u)
        if op=='stats': return self.admin_stats(u)
        if op in ('users','contests'): return self.admin_page(u,op,int(arg))
        if op=='contest': return self.admin_contest(u,int(arg))
        if op in ('mail','change','manual'):
            c=int(arg)
            r=self.get_contest(c)
            if not r: return self.send(u,'Конкурс не найден.',self.admin_back())
            back=btn('‹ Отмена','adm:home')
            if op=='mail':
                if not self.count(c): return self.send(u,'Нет участников.',self.admin_back())
                self.save(u,{'step':'admin_compose','cid':c})
                return self.send(u,f'📣 Конкурс #{c} · {esc(r["title"])}\nТолько участники этого конкурса ({self.count(c)}). Пришли одно сообщение для предпросмотра.',kb([back]))
            if r['status']!='active' or self.manual_mode(r) or r['end']<=time.time():
                return self.admin_contest(u,c)
            if op=='change':
                return self.send(u,f'Конкурс #{c}. Бот опубликует в чате конкурса уведомление о смене правил. Случайный розыгрыш отключится. Продолжить?',kb([btn('Опубликовать и изменить',f'adm:manual:{c}')],[back]))
            self.send(r['chat'],f'📢 Изменение условий конкурса #{c} · {esc(r["title"])}\nПобедителей выберет администратор бота вручную. Случайного розыгрыша не будет.')
            data=json.loads(r['data'])
            data['draw_mode']='manual'
            with self.db:
                self.q('UPDATE contests SET data=? WHERE id=?',json.dumps(data,ensure_ascii=False),c)
            try: self.api.call('editMessageReplyMarkup',chat_id=r['chat'],message_id=r['post'],reply_markup=self.join_keyboard(c))
            except APIError: pass
            return self.participant_list(u,c,0,True)
        if op=='askstop': return self.send(u,'⚠️ Отменить чужой конкурс? Участники получат уведомление.',kb([btn('🛑 Подтвердить',f'adm:stop:{arg}',style='danger')],[btn('‹ Назад',f'adm:contest:{arg}')]))
        if op=='stop':
            c=int(arg); r=self.get_contest(c)
            if r and r['status']=='active':
                self.q("UPDATE contests SET status='cancelled' WHERE id=?",c); self.db.commit()
                try: self.api.call('editMessageReplyMarkup',chat_id=r['chat'],message_id=r['post'],reply_markup=kb([btn('🚫 Конкурс отменён','closed')]))
                except APIError: pass
                for target in dict.fromkeys([r['chat'],r['owner']]):
                    try: self.send(target,f'🚫 Конкурс #{c} отменён администрацией бота.')
                    except APIError: pass
            return self.admin_contest(u,c)
        if op=='compose':
            self.save(u,{'step':'admin_compose'}); return self.send(u,'<b>📣 Новая рассылка</b>\n\n✍️ Пришли одно сообщение с текстом, фото, видео, GIF или файлом.\n✨ Форматирование сохраняется при копировании.\n👀 Перед отправкой будет предпросмотр.',self.admin_back())
        if op=='send': return self.broadcast_start(u,arg)
        if op=='history':
            rows=self.q('SELECT id,status FROM broadcasts ORDER BY id DESC LIMIT 20').fetchall()
            return self.send(u,'<b>📬 История рассылок</b>\n\n'+('Выбери рассылку.' if rows else 'Рассылок пока нет.'),kb(*[[btn(f'{ {"running":"🟢","done":"✅","cancelled":"🛑"}[r["status"]]} Рассылка #{r["id"]}',f'adm:job:{r["id"]}')] for r in rows],[btn('‹ Админ-панель','adm:home')]))
        if op=='job': return self.broadcast_status(u,int(arg))
        if op=='askcancel': return self.send(u,'🛑 Остановить отправку? Уже доставленные сообщения останутся у получателей.',kb([btn('✅ Остановить',f'adm:cancel:{arg}',style='danger')],[btn('‹ Назад',f'adm:job:{arg}')]))
        if op=='cancel':
            bid=int(arg)
            with self.db:
                self.q("UPDATE broadcasts SET status='cancelled' WHERE id=? AND status='running'",bid)
                self.q("UPDATE broadcast_targets SET status='skipped' WHERE bid=? AND status='pending'",bid)
            return self.broadcast_status(u,bid)
    def message(self,m):
        if m['chat']['type']!='private' or m.get('from',{}).get('is_bot'): return
        p=m['from']; u=p['id']; t=m.get('text',''); s=self.state(u)
        self.remember(p)
        if t=='/admin': return self.admin_home(u)
        if t=='/news': return self.news(u)
        if t in ('/unsubscribe','/stopnews'):
            self.q('DELETE FROM news_subs WHERE uid=?',u); self.db.commit(); return self.news(u)
        if t=='/id': return self.send(u,f'🆔 Твой Telegram ID: <code>{u}</code>',self.back())
        if t in ('/participations','Мои участия'): self.clear(u); return self.participations(u)
        if t=='/organizer': self.clear(u); return self.create_menu(u)
        if t=='/start' or t.startswith('/start '):
            self.clear(u); parts=t.split(maxsplit=1)
            if len(parts)==2 and re.fullmatch(r'join_\d+',parts[1]): return self.join(u,int(parts[1][5:]),p)
            return self.home(u)
        if t in ('/cancel','Отмена','✖️ Отмена'): self.clear(u); return self.home(u)
        if t in (CREATE,'/create'): return self.create(u)
        if t in (MINE,'/contests'): self.clear(u); return self.mine(u)
        if t in (CHANNELS,'/channels'): self.clear(u); return self.channels(u)
        if t in (SUPPORT,'/help'): self.clear(u); return self.support(u)
        if re.fullmatch(r'/mylot\d+',t): return self.lot(u,int(t[6:]))
        if t=='/emoji':
            self.save(u,{'step':'emoji'}); return self.send(u,'✨ Пришли сообщение с Premium-эмодзи — покажу его ID.',cancel())
        if not s: return self.home(u)
        step=s['step']
        if step=='manual_confirm': return self.send(u,'👀 Подтверди выбор кнопкой или вернись к управлению конкурсом.',kb([btn('‹ Управление',f'adm:contest:{s["cid"]}')]))
        if step=='admin_compose': return self.broadcast_input(u,m)
        if step=='admin_confirm': return self.send(u,'👀 Подтверди рассылку кнопкой или открой /admin.')
        if step in ('add','add_draft'):
            origin=m.get('forward_origin',{}); raw=origin.get('chat',{}).get('id') if origin.get('type')=='channel' else None
            if raw is None:
                val=t.strip().replace('https://t.me/','@').replace('http://t.me/','@').rstrip('/')
                if re.fullmatch(r'-?\d+',val): raw=int(val)
                elif re.fullmatch(r'@[A-Za-z0-9_]{5,}',val): raw=val
                else: return self.send(u,'❗ Пришли @username, ID или пересланный пост.')
            info=self.rights(u,raw); self.q('INSERT OR REPLACE INTO channels VALUES (?,?,?,?)',u,info['id'],info.get('title',str(raw)),info.get('username','')); self.db.commit()
            self.send(u,'✅ Канал добавлен!')
            if step=='add_draft': return self.pick_channel(u,s)
            self.clear(u); return self.channels(u)
        if step=='emoji':
            ids=[e['custom_emoji_id'] for e in m.get('entities',[]) if e['type']=='custom_emoji']; return self.send(u,'✨ '+('\n'.join('<code>'+esc(i)+'</code>' for i in ids) if ids else 'Premium-эмодзи не найдено.'))
        if step=='content':
            x=pack_message(m); items=s['items']; media=[a for a in items if 'type' in a]
            if 'type' in x:
                if len(media)>=10 or (media and (x['type']=='animation' or any(a['type']=='animation' for a in media))): return self.send(u,'⚠️ До 10 фото/видео или одна GIF.')
                items.append(x)
            elif x['text']:
                if any('type' not in a for a in items): return self.send(u,'✍️ Текст уже добавлен. Нажми «Далее» или начни заново.')
                items.append(x)
            else: return self.send(u,'❗ Пришли текст, фото, видео или GIF.')
            group=m.get('media_group_id'); show=not group or s.get('last_album')!=group
            if group: s['last_album']=group
            self.save(u,s)
            if show: self.send(u,'✅ Добавлено.',kb([btn('➡️ Далее','content_done',style='primary')],[btn('✖️ Отмена','cancel')]))
            return
        if step in ('winners','minutes'):
            if not t.isdecimal() or len(t)>7: return self.send(u,'🔢 Введи целое число.')
            n=int(t)
            if step=='winners':
                if not 1<=n<=100: return self.send(u,'❗ От 1 до 100 победителей.')
                s.update(winners=n,step='minutes'); self.save(u,s); return self.send(u,'<b>⏰ Когда завершить?</b>\n\nВыбери срок или введи минуты (1–43200).',kb([btn('⏱️ 1 час','time:60'),btn('🌙 24 часа','time:1440')],[btn('📅 7 дней','time:10080')],[btn('✖️ Отмена','cancel')]))
            if not 1<=n<=43200: return self.send(u,'❗ От 1 до 43200 минут.')
            s['minutes']=n; return self.choose_mode(u,s)
    def callback(self,q):
        self.api.call('answerCallbackQuery',callback_query_id=q['id']); p=q['from']; u=p['id']; a=q['data']; s=self.state(u)
        if a=='closed': return
        if a.startswith('join:'): return self.join(u,int(a.split(':')[1]),p)
        if q.get('message',{}).get('chat',{}).get('type')!='private': return
        self.remember(p)
        if a.startswith('adm:'): return self.admin_callback(u,a)
        if a.startswith('news:'):
            if a=='news:on': self.q('INSERT OR IGNORE INTO news_subs VALUES (?)',u)
            elif a=='news:off': self.q('DELETE FROM news_subs WHERE uid=?',u)
            self.db.commit(); return self.news(u)
        if a in ('cancel','home'): self.clear(u); return self.home(u)
        if a=='how': self.clear(u); return self.how(u)
        if a=='participations': self.clear(u); return self.participations(u)
        if a.startswith('parts:'): return self.participations(u,int(a.split(':')[1]))
        if a=='create': self.clear(u); return self.create_menu(u)
        if a=='support': return self.support(u)
        if a=='new': return self.create(u)
        if a=='mine': self.clear(u); return self.mine(u)
        if a=='add': return self.add_prompt(u)
        if a=='add_draft' and s and s['step']=='channel': return self.add_prompt(u,True)
        if a=='content_done' and s and s['step']=='content':
            if not s['items']: return self.send(u,'✍️ Сначала добавь текст или медиа.')
            return self.pick_channel(u,s)
        if a.startswith('choose:') and s and s['step']=='channel':
            c=int(a.split(':')[1]); r=self.q('SELECT 1 FROM channels WHERE uid=? AND chat=?',u,c).fetchone()
            if not r: return
            self.rights(u,c); s.update(chat=c,sponsors=[]); return self.sponsors_menu(u,s)
        if a.startswith('sponsor:') and s and s['step']=='sponsors':
            c=int(a.split(':')[1]); r=self.q('SELECT 1 FROM channels WHERE uid=? AND chat=?',u,c).fetchone()
            if not r or c==s['chat']: return
            selected=s['sponsors']
            if c in selected: selected.remove(c)
            elif len(selected)<10: self.rights(u,c); selected.append(c)
            else: return self.send(u,'⚠️ Максимум 10 дополнительных каналов.')
            return self.sponsors_menu(u,s)
        if a=='sponsors_done' and s and s['step']=='sponsors':
            s['step']='winners'; self.save(u,s); return self.send(u,'<b>🏆 Сколько победителей?</b>\n\nВведи число от 1 до 100.',cancel())
        if a.startswith('time:') and s and s['step']=='minutes': s['minutes']=int(a.split(':')[1]); return self.choose_mode(u,s)
        if a in ('mode:random','mode:manual') and s and s['step']=='mode':
            if a=='mode:manual' and not self.is_admin(u): return self.send(u,'🔒 Нет доступа.')
            s['draw_mode']=a.split(':')[1]; return self.preview(u,s)
        if a.startswith('minepage:'): return self.mine(u,int(a.split(':')[1]))
        if a.startswith(('plist:','picklist:')):
            op,c,page=a.split(':'); return self.participant_list(u,int(c),int(page),op=='picklist')
        if a.startswith('pick:'):
            _,c,uid,page=a.split(':'); return self.pick_toggle(u,int(c),int(uid),int(page))
        if a.startswith('pickreview:'): return self.pick_review(u,int(a.split(':')[1]))
        if a.startswith('pickfinal:'):
            _,c,nonce=a.split(':'); return self.pick_final(u,int(c),nonce)
        if a=='publish' and s: return self.publish(u,s)
        if a.startswith(('ch:','remove:')):
            c=int(a.split(':')[1]); r=self.q('SELECT * FROM channels WHERE uid=? AND chat=?',u,c).fetchone()
            if not r: return
            if a.startswith('remove:'):
                self.q('DELETE FROM channels WHERE uid=? AND chat=?',u,c); self.db.commit(); return self.channels(u)
            return self.send(u,f'<b>📣 {esc(r["title"])}</b>\n\n🆔 <code>{c}</code>',kb([btn('🗑️ Удалить из списка',f'remove:{c}',style='danger')],[btn('📂 К списку','channels')]))
        if a=='channels': return self.channels(u)
        if a.startswith(('lot:','askdraw:','askstop:','draw:','stop:','result:')):
            op,raw=a.split(':'); c=int(raw); r=self.get_contest(c)
            if not r or r['owner']!=u: return
            if op=='lot': return self.lot(u,c)
            if op=='result' and r['status']=='finished': self.announce(r); return self.lot(u,c)
            if r['status']!='active': return self.lot(u,c)
            if self.manual_mode(r) and op in ('askdraw','draw'): return self.lot(u,c)
            if op in ('askdraw','askstop'): return self.send(u,'⚠️ Подтверди действие. Изменить итоги потом нельзя.',kb([btn('✅ Подтвердить',('draw:' if op=='askdraw' else 'stop:')+raw,style='danger')],[btn('↩️ Назад','lot:'+raw)]))
            if op=='draw': self.rights(u,r['chat']); self.draw(c); return self.lot(u,c)
            if op=='stop':
                self.q('UPDATE contests SET status=? WHERE id=?','cancelled',c); self.db.commit()
                try: self.api.call('editMessageReplyMarkup',chat_id=r['chat'],message_id=r['post'],reply_markup=kb([btn('🚫 Конкурс отменён','closed')]))
                except APIError: pass
                self.send(r['chat'],f'🚫 Конкурс #{c} отменён организатором.'); return self.lot(u,c)
        if a=='faq_admin': return self.send(u,'⚙️ Добавь бота администратором.\n🎲 Создай конкурс и выбери канал.\n🏆 Ручной выбор доступен только администратору бота.')
        if a=='faq_user': return self.send(u,'🎁 Нажми «Участвовать».\n✅ Подпишись на канал.\n🏆 Итоги появятся в канале.')
        if a=='premium': return self.send(u,'✨ Пришли форматированный пост с Premium-эмодзи. Бот сохраняет их ID.\n🔑 Доступ зависит от разрешений Telegram.\n🆔 Команда /emoji покажет ID эмодзи.')
    def update(self,up):
        try:
            if 'message' in up: self.message(up['message'])
            elif 'callback_query' in up: self.callback(up['callback_query'])
        except (ValueError,APIError) as e:
            u=(up.get('message') or up.get('callback_query',{})).get('from',{}).get('id')
            msg=str(e) if isinstance(e,ValueError) else ('Telegram не разрешил действие. Проверь права бота, формат сообщения и доступ к Premium-эмодзи.' if e.code else 'Нет связи с Telegram. Попробуй ещё раз.')
            if u:
                try: self.send(u,'⚠️ '+esc(msg))
                except APIError: pass
            logging.warning('Обработка: %s',type(e).__name__)
    def run(self):
        self.me=self.api.call('getMe')
        self.api.call('deleteWebhook',drop_pending_updates=False)
        print('✅ Бот запущен: @'+self.me['username'],flush=True)
        print('Открой https://t.me/'+self.me['username']+' и нажми /start. Не закрывай это окно.',flush=True)
        print('✅ Создание розыгрышей доступно всем пользователям.',flush=True)
        try: self.api.call('setMyCommands',commands=[{'command':'start','description':'🎲 Главное меню'},{'command':'organizer','description':'🏆 Меню организатора'},{'command':'participations','description':'🎟️ Мои участия'},{'command':'id','description':'🆔 Мой Telegram ID'},{'command':'contests','description':'🗃️ Мои конкурсы'},{'command':'channels','description':'📂 Каналы и чаты'},{'command':'help','description':'💬 Поддержка'},{'command':'emoji','description':'✨ ID Premium-эмодзи'},{'command':'news','description':'🔔 Новости и подписка'},{'command':'cancel','description':'✖️ Отмена'}])
        except APIError as e: logging.warning('Не удалось установить команды: код %s. Бот продолжает работу.',e.code)
        for uid in self.admin_ids():
            try: self.api.call('setMyCommands',scope={'type':'chat','chat_id':uid},commands=[{'command':'start','description':'🎲 Главное меню'},{'command':'admin','description':'⚙️ Админ-панель'},{'command':'id','description':'🆔 Мой ID'},{'command':'news','description':'🔔 Новости'}])
            except APIError: pass
        offset=int(self.setting('offset','0'))
        while True:
            try:
                self.tick()
                self.broadcast_tick()
                for up in self.api.call('getUpdates',offset=offset,timeout=1 if self.broadcast_pending() else 10,allowed_updates=['message','callback_query']):
                    try: self.update(up)
                    except Exception as e: logging.error('Локальная ошибка обработки: %s',type(e).__name__)
                    offset=up['update_id']+1; self.set_setting('offset',offset)
            except APIError as e:
                logging.warning('Telegram API: %s',e.code)
                if e.code in (401,403,409): raise
                time.sleep(3)

# Токен вводится один раз или читается из token.txt.
DEFAULT_TOKEN = ''

def console(message):
    if sys.stdout is not None:
        print(message,flush=True)

def ask_token(message):
    if sys.stdin is not None and sys.stdin.isatty():
        try: return input(message+'\nТокен: ').strip()
        except (EOFError,KeyboardInterrupt): return ''
    try:
        import tkinter as tk
        from tkinter import simpledialog
        root=tk.Tk(); root.withdraw()
        try: return (simpledialog.askstring('BLACK RANDOM',message,show='*',parent=root) or '').strip()
        finally: root.destroy()
    except Exception: return ''

def hold(message):
    console(message)
    if sys.stdin is not None and sys.stdin.isatty():
        try: input('Нажми Enter, чтобы закрыть окно...')
        except (EOFError,KeyboardInterrupt): pass
    else:
        try:
            import tkinter as tk
            from tkinter import messagebox
            root=tk.Tk(); root.withdraw()
            try: messagebox.showerror('BLACK RANDOM',message,parent=root)
            finally: root.destroy()
        except Exception: pass

def main():
    for stream in (sys.stdout,sys.stderr):
        if stream is not None and hasattr(stream,'reconfigure'):
            try: stream.reconfigure(encoding='utf-8',errors='replace')
            except (OSError,ValueError): pass
    if os.name=='nt':
        try: os.system('title BLACK RANDOM - Telegram Bot')
        except OSError: pass
    data=Path(os.environ.get('BOT_DATA_DIR') or BASE).resolve()
    data.mkdir(parents=True,exist_ok=True)
    try:
        with (data/'.black_random_write_test').open('w',encoding='utf-8') as f: f.write('ok')
        (data/'.black_random_write_test').unlink()
    except OSError:
        data=Path(os.environ.get('LOCALAPPDATA') or Path.home())/'BlackRandomBot'
        data.mkdir(parents=True,exist_ok=True)
    logging.basicConfig(level=logging.INFO,format='%(asctime)s %(levelname)s %(message)s',handlers=[logging.FileHandler(data/'black_random.log',encoding='utf-8'),logging.StreamHandler()])
    console('🎲 BLACK RANDOM | Запуск...')
    console('База данных: '+str(data/'contests.sqlite3'))
    console('Админ-панель: /admin · ID 1681939493')
    path=data/'token.txt'
    # Hosting environment takes precedence over local token.txt.
    token=os.environ.get('BOT_TOKEN','').strip() or DEFAULT_TOKEN
    if not token and path.is_file():
        try: token=path.read_text(encoding='utf-8-sig').strip()
        except OSError: pass
    while True:
        if not re.fullmatch(r'\d+:[A-Za-z0-9_-]+',token):
            if os.name!='nt' and (sys.stdin is None or not sys.stdin.isatty()):
                console('Ошибка: задай BOT_TOKEN в переменных окружения хостинга.'); return
            token=ask_token('Введи действующий токен от @BotFather.')
            if not token: return
            if re.fullmatch(r'\d+:[A-Za-z0-9_-]+',token):
                try: path.write_text(token,encoding='utf-8')
                except OSError: pass
            continue
        bot=None
        try:
            console('Подключение к Telegram...')
            bot=Bot(Telegram(token),data/'contests.sqlite3')
            bot.run()
            return
        except APIError as e:
            logging.warning('Ошибка подключения: код %s',e.code)
            if e.code in (401,404):
                if os.name!='nt' and (sys.stdin is None or not sys.stdin.isatty()):
                    console('Ошибка: Telegram отклонил BOT_TOKEN. Обнови токен на хостинге.'); return
                token=ask_token('Telegram отклонил токен. Получи новый в @BotFather и введи его здесь.')
                if not token: return
                if re.fullmatch(r'\d+:[A-Za-z0-9_-]+',token):
                    try: path.write_text(token,encoding='utf-8')
                    except OSError: pass
            elif e.code==409:
                hold('⚠️ Этот токен уже используется другой копией бота. Закрой её (в том числе на сервере) и открой этот файл снова.'); return
            elif e.code==403:
                hold('Telegram запретил подключение (403). Проверь состояние бота в @BotFather.'); return
            else:
                console('⚠️ Нет подключения или временная ошибка Telegram. Повтор через 5 секунд. Код: '+str(e.code))
                time.sleep(5)
        except KeyboardInterrupt:
            console('Бот остановлен.'); return
        except Exception as e:
            # Не выводим URL запроса, который может содержать токен.
            logging.error('Ошибка запуска: %s',type(e).__name__)
            hold('⚠️ Ошибка: '+type(e).__name__+'. Проверь Python и доступ к папке. Журнал: '+str(data/'black_random.log')); return
        finally:
            if bot is not None: bot.db.close()

if __name__=='__main__':
    try: main()
    except KeyboardInterrupt: console('Бот остановлен.')
    except Exception as e: hold('Ошибка запуска: '+type(e).__name__+'. Убедись, что установлен Python 3.9 или новее.')
