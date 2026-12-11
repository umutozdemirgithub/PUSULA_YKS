"""HTTPS desktop launcher; the existing browser/PWA remains the UI and data owner."""
import tkinter as tk
from tkinter import ttk,messagebox
import threading
import queue
import webbrowser
from desktop_common import VERSION,data_dir,load_address,save_address,probe

def main():
    root=tk.Tk(); root.title(f'Pusula YKS {VERSION} PREMIUM — Online'); root.geometry('650x360'); root.minsize(480,340)
    config=data_dir('Online')/'connection.json'
    address=tk.StringVar(value=load_address(config)); status=tk.StringVar(value='Güvendiğiniz merkezi HTTPS sunucusunu girin.')
    frame=ttk.Frame(root,padding=24);frame.pack(fill='both',expand=True)
    ttk.Label(frame,text='Pusula YKS · Online',font=('Segoe UI',22,'bold')).pack(anchor='w')
    ttk.Label(frame,text='Merkezi sunucu bağlantısı').pack(anchor='w',pady=(14,4))
    field=ttk.Entry(frame,textvariable=address);field.pack(fill='x');field.focus()
    ttk.Label(frame,textvariable=status,wraplength=550).pack(anchor='w',pady=12)
    ttk.Label(frame,text='Giriş ve akademik kayıtlar tarayıcıda açılır. Sunucu değişikliğinde yeni adres için yeniden giriş yapın; eski sunucunun bekleyen kayıtlarını önce eşitleyin.',wraplength=550).pack(anchor='w',pady=8)
    q=queue.Queue()
    def run(open_app):
        value=address.get();field.configure(state='disabled'); test.configure(state='disabled'); launch.configure(state='disabled');status.set('HTTPS bağlantısı doğrulanıyor…')
        def worker():
            try:q.put((probe(value),None,open_app))
            except Exception as exc:q.put((None,str(exc),False))
        threading.Thread(target=worker,daemon=True).start();root.after(100,poll)
    def poll():
        try:url,error,open_app=q.get_nowait()
        except queue.Empty:root.after(100,poll);return
        field.configure(state='normal');test.configure(state='normal');launch.configure(state='normal')
        if error:status.set('Bağlantı başarısız: '+error);return
        status.set(f'Bağlantı başarılı · Pusula YKS {VERSION}')
        if open_app:
            try:
                save_address(config,url);address.set(url)
                if not webbrowser.open(url+'/'):raise RuntimeError('Varsayılan tarayıcı açılamadı.')
            except Exception as exc:messagebox.showerror('Pusula YKS',str(exc),parent=root)
    buttons=ttk.Frame(frame);buttons.pack(fill='x',pady=8)
    test=ttk.Button(buttons,text='Bağlantıyı test et',command=lambda:run(False));test.pack(side='left',padx=(0,8))
    launch=ttk.Button(buttons,text='Kaydet ve uygulamayı aç',command=lambda:run(True));launch.pack(side='left')
    root.mainloop()
if __name__=='__main__':main()
