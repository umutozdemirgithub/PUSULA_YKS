"""Frozen Windows launcher with an embedded loopback-only FastAPI service."""
import os
import sys
import socket
import threading
import queue
import tkinter as tk
from tkinter import ttk,messagebox,filedialog
import webbrowser
from pathlib import Path
from desktop_common import data_dir,VERSION
import offline_core

PORT=8765
URL=f'http://127.0.0.1:{PORT}'

def main():
    root=tk.Tk();root.title(f'Pusula YKS {VERSION} PREMIUM — Offline');root.geometry('650x410');root.minsize(560,390);root.configure(bg='#101d36')
    status=tk.StringVar(value='Yerel çalışma alanı hazırlanıyor…')
    style=ttk.Style(root);style.theme_use('clam');style.configure('Pusula.TButton',font=('Segoe UI',11,'bold'),padding=12,background='#087f98',foreground='white');style.map('Pusula.TButton',background=[('active','#0aa5b5'),('disabled','#40536d')]);style.configure('TButton',padding=8,font=('Segoe UI',10));style.configure('TLabel',font=('Segoe UI',10))
    frame=tk.Frame(root,bg='#101d36',padx=30,pady=24);frame.pack(fill='both',expand=True)
    tk.Label(frame,text='PUSULA  /  PREMIUM',bg='#101d36',fg='#52e8d4',font=('Segoe UI',11,'bold')).pack(anchor='w')
    tk.Label(frame,text='Yerel çalışma merkezi',bg='#101d36',fg='white',font=('Segoe UI',24,'bold')).pack(anchor='w',pady=(8,0))
    tk.Label(frame,textvariable=status,wraplength=560,bg='#101d36',fg='#a7dcec',font=('Segoe UI',12),justify='left').pack(anchor='w',pady=16)
    tk.Label(frame,text='Yerel ve özel çalışma alanı. Uygulama açıldığında sunucu bildirim alanında çalışmaya devam eder.',wraplength=560,bg='#101d36',fg='#d6e0f2',font=('Segoe UI',11),justify='left').pack(anchor='w')
    server=None; worker=None; sock=None; closing=False; tray=None; tray_ready=threading.Event(); events=queue.Queue()
    def open_app():
        if server is not None and server.started and worker.is_alive():
            if not webbrowser.open(URL+'/'):messagebox.showerror('Pusula','Tarayıcı açılamadı.',parent=root)
            elif tray_ready.is_set():root.withdraw()
        else:messagebox.showerror('Pusula','Yerel sunucu henüz hazır değil.',parent=root)
    def make_backup():
        path=filedialog.asksaveasfilename(parent=root,title='Şifrelenmemiş yerel yedek — güvenli bir konum seçin',defaultextension='.sqlite3',filetypes=[('SQLite yedek','*.sqlite3')])
        if path:
            try:offline_core.backup(path);messagebox.showinfo('Pusula','Yedek oluşturuldu. Kişisel veriler içerir; güvenli saklayın.',parent=root)
            except Exception as exc:messagebox.showerror('Yedekleme hatası',str(exc),parent=root)
    buttons=tk.Frame(frame,bg='#101d36');buttons.pack(fill='x',pady=14)
    launch=ttk.Button(buttons,text='Uygulamayı aç',style='Pusula.TButton',state='disabled',command=open_app);launch.pack(side='left',padx=(0,8))
    backup=ttk.Button(buttons,text='Veritabanını yedekle',state='disabled',command=make_backup);backup.pack(side='left')
    def show_window():
        root.deiconify();root.lift()
    def setup_tray():
        nonlocal tray
        import pystray
        from PIL import Image,ImageDraw
        image=Image.new('RGBA',(64,64),'#142846');d=ImageDraw.Draw(image);d.rounded_rectangle((3,3,61,61),radius=14,fill='#143456');d.polygon([(32,8),(39,25),(56,32),(39,39),(32,56),(25,39),(8,32),(25,25)],fill='#45e8d3')
        def item(label,action,default=False):return pystray.MenuItem(label,lambda icon,entry:events.put(action),default=default)
        tray=pystray.Icon('PusulaYKS',image,'Pusula YKS · Yerel sunucu',pystray.Menu(item('Pusula’yı aç','open',True),item('Sunucu durumu','show'),item('Veritabanını yedekle','backup'),item('Tamamen kapat','exit')))
        def ready(icon):icon.visible=True;tray_ready.set()
        def runner():
            try:tray.run(setup=ready)
            except Exception:events.put('tray-error')
        threading.Thread(target=runner,daemon=True).start()
    def poll_tray():
        while True:
            try:action=events.get_nowait()
            except queue.Empty:break
            if action=='open':open_app()
            elif action=='show':show_window()
            elif action=='backup':show_window();make_backup()
            elif action=='exit':show_window();close()
            elif action=='tray-error':tray_ready.clear();show_window();status.set('Bildirim alanı açılamadı. Pencereyi açık tutun.')
        if not closing:root.after(120,poll_tray)
    def hide_or_close():
        if tray_ready.is_set() and worker is not None and worker.is_alive():root.withdraw()
        else:close()
    def close():
        nonlocal closing
        if closing:return
        if server is not None and worker is not None and worker.is_alive():
            if not messagebox.askyesno('Pusula','Yerel sunucu durdurulsun mu? Açık işlemleri önce tamamlayın.',parent=root):return
            closing=True;server.should_exit=True;status.set('Sunucu durduruluyor…');root.after(100,wait_close)
        else:
            closing=True
            if tray is not None:tray.stop()
            root.destroy()
    def wait_close():
        if worker is not None and worker.is_alive():root.after(100,wait_close);return
        if tray is not None:tray.stop()
        root.destroy()
    root.protocol('WM_DELETE_WINDOW',hide_or_close)
    def start():
        nonlocal server,worker,sock
        try:
            # Bind ourselves so another process cannot impersonate this installation.
            sock=socket.socket(socket.AF_INET,socket.SOCK_STREAM)
            if os.name=='nt':sock.setsockopt(socket.SOL_SOCKET,socket.SO_EXCLUSIVEADDRUSE,1)
            sock.bind(('127.0.0.1',PORT));sock.listen(128)
            import uvicorn
            from server.app import app
            from starlette.middleware.trustedhost import TrustedHostMiddleware
            app.add_middleware(TrustedHostMiddleware,allowed_hosts=['127.0.0.1'])
            server=uvicorn.Server(uvicorn.Config(app,host='127.0.0.1',port=PORT,proxy_headers=False,log_config=None,access_log=False,timeout_graceful_shutdown=10))
            def serve():
                try:server.run(sockets=[sock])
                finally:sock.close()
            worker=threading.Thread(target=serve,daemon=True);worker.start();root.after(100,check_ready)
        except Exception as exc:
            if sock:sock.close()
            status.set('Sunucu başlatılamadı: '+str(exc))
    def check_ready():
        if closing:return
        if server.started and worker.is_alive():
            launch.configure(state='normal');backup.configure(state='normal');status.set('Yerel sunucu hazır · '+URL);
            try:setup_tray()
            except Exception:status.set('Sunucu hazır; bildirim alanı kullanılamıyor.')
            def auto_open(attempt=0):
                if tray_ready.is_set() or attempt>=30:open_app()
                else:root.after(100,lambda:auto_open(attempt+1))
            auto_open();root.after(1000,watch)
        elif worker.is_alive():root.after(100,check_ready)
        else:status.set('Sunucu başlatılamadı. Yerel veritabanı veya portu kontrol edin.')
    def watch():
        if closing:return
        if not worker.is_alive():
            status.set('Yerel sunucu durdu. Uygulamayı yeniden başlatın.');launch.configure(state='disabled');show_window();return
        root.after(1000,watch)
    def setup():
        try:
            local=data_dir('Offline')
            # Windowed frozen applications may have no standard streams.
            if sys.stderr is None or sys.stdout is None:
                stream=open(local/'desktop.log','a',encoding='utf-8',buffering=1)
                if sys.stderr is None:sys.stderr=stream
                if sys.stdout is None:sys.stdout=stream
            path=offline_core.configure(local/'data')
            tk.Label(frame,text='Veri deposu · '+str(path),wraplength=550,bg='#101d36',fg='#9eafc8',justify='left',font=('Segoe UI',9)).pack(anchor='w')
            if not offline_core.needs_coach():start();return
            dialog=tk.Toplevel(root);dialog.title('Pusula · İlk koç hesabı');dialog.geometry('460x420');dialog.minsize(420,390);dialog.transient(root);dialog.grab_set();dialog.protocol('WM_DELETE_WINDOW',root.destroy)
            box=ttk.Frame(dialog,padding=20);box.pack(fill='both',expand=True);values=[]
            for label,secret in [('E-posta',False),('Ad soyad',False),('Şifre (en az 12 karakter)',True),('Şifre tekrar',True)]:
                ttk.Label(box,text=label).pack(anchor='w');v=tk.StringVar();values.append(v);ttk.Entry(box,textvariable=v,show='*' if secret else '',width=40).pack(fill='x',pady=(0,8))
            def submit():
                try:offline_core.create_first_coach(*(v.get() for v in values));dialog.destroy();start()
                except Exception as exc:messagebox.showerror('Hesap oluşturulamadı',str(exc),parent=dialog)
            ttk.Button(box,text='Koç hesabını oluştur',command=submit).pack(anchor='e')
        except Exception as exc:status.set('Yerel veri deposu açılamadı: '+str(exc))
    root.after(100,setup);root.after(120,poll_tray);root.mainloop()
if __name__=='__main__':main()
