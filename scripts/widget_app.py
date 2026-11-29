#!/usr/bin/python3
# -*- coding: utf-8 -*-
"""
特勤收益桌面挂件 —— 无边框 / 置顶 / 可拖动 的 macOS 原生小窗（PyObjC + WKWebView）
由 widget/特勤收益.app 启动；数据由 scripts/fetch_manufacture.py 定时刷新。
"""
import os
import sys
import subprocess
import threading

import objc
from AppKit import (
    NSApplication, NSApplicationActivationPolicyAccessory, NSApp, NSWindow,
    NSViewWidthSizable, NSViewHeightSizable, NSColor, NSMakeRect, NSMakePoint,
    NSEvent, NSEventMaskRightMouseDown, NSEventMaskKeyDown,
    NSEventModifierFlagCommand, NSMenu, NSMenuItem, NSTimer,
    NSUserDefaults, NSStringFromRect, NSRectFromString, NSScreen,
    NSWindowCollectionBehaviorCanJoinAllSpaces,
    NSWindowCollectionBehaviorFullScreenAuxiliary,
)
from Foundation import NSObject, NSURL
from WebKit import WKWebView, WKWebViewConfiguration, WKUserContentController

ROOT = os.environ.get("DELTA_ROOT") or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HTML = os.path.join(ROOT, "widget", "特勤收益挂件.html")
SCRIPT = os.path.join(ROOT, "scripts", "fetch_manufacture.py")
PY = "/usr/bin/python3"
W, H = 356, 486
FLOAT_LEVEL = 3


def log(msg):
    try:
        os.write(1, ("[widget] %s\n" % msg).encode())
    except OSError:
        pass


class WidgetWindow(NSWindow):
    def canBecomeKeyWindow(self):
        return True

    def canBecomeMainWindow(self):
        return True


class DragHandler(NSObject):
    def userContentController_didReceiveScriptMessage_(self, controller, message):
        win = getattr(self, "win", None)

        # 页面上的按钮（如右上角关闭）通过 "win" 通道下发指令
        if message.name() == "win":
            cmd = str(message.body() or "")
            if cmd == "quit":
                log("close button -> quit")
                self.save_pos(win)
                NSApp().terminate_(None)
            elif cmd == "hide" and win is not None:
                win.orderOut_(None)
            return

        ev = NSApp().currentEvent()
        if win is not None and ev is not None:
            try:
                win.performWindowDragWithEvent_(ev)
            except Exception:
                pass

    def save_pos(self, win):
        if win is None:
            return
        try:
            NSUserDefaults.standardUserDefaults().setObject_forKey_(
                NSStringFromRect(win.frame()), "pos")
        except Exception:
            pass


class AppDelegate(NSObject):
    def applicationDidFinishLaunching_(self, note):
        self.window = None
        self.web = None
        self.mtime = None
        self.pinned = True
        self.build_window()
        # 推迟到 run loop 启动后再加载页面，避免阻塞主线程导致定时器不触发
        NSTimer.scheduledTimerWithTimeInterval_target_selector_userInfo_repeats_(
            0.05, self, "deferredStart:", None, False)

    def deferredStart_(self, timer):
        try:
            log("deferred start")
            self.render_page()
            self.start_timer()
            self.install_monitors()
        except BaseException:
            import traceback
            log("EXC " + traceback.format_exc())

    # ---------- 窗口 ----------
    def build_window(self):
        rect = NSMakeRect(0, 0, W, H)
        win = WidgetWindow.alloc().initWithContentRect_styleMask_backing_defer_(rect, 0, 2, False)
        win.setOpaque_(False)
        win.setBackgroundColor_(NSColor.clearColor())
        win.setHasShadow_(True)
        win.setLevel_(FLOAT_LEVEL)
        win.setCollectionBehavior_(
            NSWindowCollectionBehaviorCanJoinAllSpaces | NSWindowCollectionBehaviorFullScreenAuxiliary)
        win.setMovableByWindowBackground_(False)

        host = win.contentView()
        host.setWantsLayer_(True)
        host.layer().setCornerRadius_(16.0)
        host.layer().setMasksToBounds_(True)

        cfg = WKWebViewConfiguration.alloc().init()
        ucc = WKUserContentController.alloc().init()
        self.handler = DragHandler.alloc().init()
        self.handler.win = win
        ucc.addScriptMessageHandler_name_(self.handler, "drag")
        ucc.addScriptMessageHandler_name_(self.handler, "win")
        cfg.setUserContentController_(ucc)

        web = WKWebView.alloc().initWithFrame_configuration_(rect, cfg)
        try:
            web.setValue_forKey_(False, "drawsBackground")
        except Exception:
            pass
        web.setAutoresizingMask_(NSViewWidthSizable | NSViewHeightSizable)
        host.addSubview_(web)

        self.window, self.web = win, web
        self.restore_position()
        win.makeKeyAndOrderFront_(None)

    def restore_position(self):
        d = NSUserDefaults.standardUserDefaults()
        saved = d.stringForKey_("pos")
        if saved:
            r = NSRectFromString(saved)
            if r.size.width > 10:
                for s in NSScreen.screens():
                    if s.visibleFrame().origin.x - W < r.origin.x < s.visibleFrame().size.width:
                        self.window.setFrame_display_(r, False)
                        return
        vf = NSScreen.mainScreen().visibleFrame()
        self.window.setFrameOrigin_(
            NSMakePoint(vf.origin.x + vf.size.width - W - 36,
                        vf.origin.y + vf.size.height - H - 36))

    # ---------- 内容 ----------
    def render_page(self):
        try:
            with open(HTML, encoding="utf-8") as f:
                html = f.read()
        except OSError as e:
            log("load: read failed %r" % (e,))
            self.web.loadHTMLString_baseURL_(
                "<body style='background:#17171a;color:#eee;font:13px -apple-system;padding:18px'>"
                "找不到挂件页面<br><span style='color:#888'>%s</span></body>" % HTML, None)
            return
        base = NSURL.fileURLWithPath_(os.path.dirname(HTML))
        self.web.loadHTMLString_baseURL_(html, base)
        self.mtime = self.file_mtime()

    def file_mtime(self):
        try:
            return os.path.getmtime(HTML)
        except OSError:
            return None

    def reload_page(self):
        self.web.evaluateJavaScript_completionHandler_("location.reload()", None)

    # ---------- 定时检查更新 ----------
    def start_timer(self):
        t = NSTimer.scheduledTimerWithTimeInterval_target_selector_userInfo_repeats_(
            8.0, self, "tick:", None, True)
        # 每 10 分钟自动拉一次行情
        NSTimer.scheduledTimerWithTimeInterval_target_selector_userInfo_repeats_(
            600.0, self, "autoRefresh:", None, True)
        NSTimer.scheduledTimerWithTimeInterval_target_selector_userInfo_repeats_(
            3.0, self, "autoRefresh:", None, False)

    def autoRefresh_(self, timer):
        self.refreshData_(None)

    def tick_(self, timer):
        m = self.file_mtime()
        if m and m != self.mtime:
            self.mtime = m
            self.render_page()

    # ---------- 右键菜单 / 键盘 ----------
    def install_monitors(self):
        def on_right(ev):
            self.show_menu(ev)
            return None

        def on_key(ev):
            code = ev.keyCode()
            if code == 53:                      # Esc 隐藏
                self.window.orderOut_(None)
                return None
            if code == 12 and (ev.modifierFlags() & NSEventModifierFlagCommand):  # ⌘Q
                NSApp().terminate_(None)
                return None
            return ev

        NSEvent.addLocalMonitorForEventsMatchingMask_handler_(NSEventMaskRightMouseDown, on_right)
        NSEvent.addLocalMonitorForEventsMatchingMask_handler_(NSEventMaskKeyDown, on_key)

    def show_menu(self, ev):
        m = NSMenu.alloc().init()
        for title, sel in (("立即刷新行情", "refreshData:"),
                           ("重新载入页面", "reloadPage:")):
            it = m.addItemWithTitle_action_keyEquivalent_(title, sel, "")
            it.setTarget_(self)
        m.addItem_(NSMenuItem.separatorItem())
        pin = m.addItemWithTitle_action_keyEquivalent_(
            "取消置顶" if self.pinned else "置顶显示", "togglePin:", "")
        pin.setTarget_(self)
        pin.setState_(1 if self.pinned else 0)
        m.addItem_(NSMenuItem.separatorItem())
        q = m.addItemWithTitle_action_keyEquivalent_("退出挂件", "quitApp:", "")
        q.setTarget_(self)
        NSMenu.popUpContextMenu_withEvent_forView_(m, ev, self.web)

    def refreshData_(self, sender):
        def job():
            try:
                r = subprocess.run([PY, SCRIPT], cwd=ROOT, timeout=120,
                                   capture_output=True, text=True)
                log("refresh rc=%s" % r.returncode)
            except Exception as e:
                log("refresh fail %r" % (e,))
            self.performSelectorOnMainThread_withObject_waitUntilDone_("reloadPage:", None, False)

        threading.Thread(target=job, daemon=True).start()

    def reloadPage_(self, sender):
        self.render_page()

    def togglePin_(self, sender):
        self.pinned = not self.pinned
        self.window.setLevel_(FLOAT_LEVEL if self.pinned else 0)

    def quitApp_(self, sender):
        NSApp().terminate_(None)

    def applicationWillTerminate_(self, note):
        if self.window is not None:
            NSUserDefaults.standardUserDefaults().setObject_forKey_(
                NSStringFromRect(self.window.frame()), "pos")


def main():
    log("boot")
    app = NSApplication.sharedApplication()
    app.setActivationPolicy_(NSApplicationActivationPolicyAccessory)
    delegate = AppDelegate.alloc().init()
    app.setDelegate_(delegate)
    app.run()


if __name__ == "__main__":
    main()
