// The RL Practice Hub hub drawn inside Rocket League.
//
// The app runs a hidden (headless) Edge on its hub pages (POST /api/ingame/start answers with the page's
// DevTools websocket). This class connects to it over 127.0.0.1, streams the page's frames (JPEG screencast),
// draws them full screen in BakkesMod's ImGui overlay and sends mouse, keyboard and controller input back.
// Pages call window.rlph("show" | "hide" | "freeplay"), a DevTools binding added here.
#pragma once
#include <windows.h>
#include <d3d11.h>
#include <wincodec.h>
#include <wincrypt.h>
#include <winhttp.h>
#include <xinput.h>

#include <algorithm>
#include <atomic>
#include <cmath>
#include <cstring>
#include <chrono>
#include <condition_variable>
#include <cstdio>
#include <deque>
#include <functional>
#include <mutex>
#include <string>
#include <thread>
#include <vector>

#include "imgui.h"
#include "json.h"

class InGameUI {
public:
    // run on the game thread (togglemenu, load_freeplay, ...)
    std::function<void(std::function<void()>)> onGameThread;
    std::function<void(const std::string&)> command;      // a BakkesMod console command (game thread)
    std::function<void(const std::string&)> logLine;
    std::function<bool()> launchApp;                      // start RL Practice Hub (no window); false if unknown
    std::function<void()> fallback;                       // couldn't draw in game: the separate hub window
    static constexpr const char* kMenu = "rlphui";

    bool open = false;                                   // BakkesMod has our window open

    void Stop() {
        stop_ = true;
        sendCv_.notify_all();
        CloseWs();
        for (auto* t : {&worker_, &sender_})
            if (t->joinable()) t->join();
        ReleaseTexture();
    }

    // Show the hub (F7 / launch / match over). page: e.g. "/game.html" (empty: stay on the current page).
    void Show(const std::string& page = "") {
        if (!page.empty()) pendingPage_ = page;
        wantOpen_ = true;
        if (connected_) { ApplyPage(); OpenMenu(); return; }
        EnsureWorker();
    }
    void Hide() { wantOpen_ = false; if (open) CloseMenu(); }
    void Toggle() { if (open) Hide(); else Show(); }

    // ---- PluginWindow hooks
    void OnOpen() {
        open = true;
        if (!connected_) { EnsureWorker(); return; }
        Send(R"({"id":20,"method":"Page.startScreencast","params":{"format":"jpeg","quality":90}})");
        Send(R"({"id":21,"method":"Page.captureScreenshot","params":{"format":"jpeg","quality":90}})");   // a frame now
        Eval("window.rlphShown&&rlphShown()");
    }
    void OnClose() {
        open = false;
        // BakkesMod closes its windows on Esc by itself. The hub wants Esc to step back a screen (the page
        // hides the hub itself from the front menu), so reopen and hand the Esc to the page.
        if (wantOpen_ && connected_ && (GetAsyncKeyState(VK_ESCAPE) & 0x8000)) {
            if (GetTickCount64() - escSentAt_ > 300) {
                Key("rawKeyDown", VK_ESCAPE, "Escape", "Escape");
                Key("keyUp", VK_ESCAPE, "Escape", "Escape");
            }
            OpenMenu();
            return;
        }
        wantOpen_ = false;
        if (connected_) {
            Send(R"({"id":22,"method":"Page.stopScreencast"})");
            Eval("window.rlphHidden&&rlphHidden()");
        }
    }

    void Render() {
        ImGuiIO& io = ImGui::GetIO();
        UploadFrame();
        const ImVec2 size = io.DisplaySize;
        CheckSize(size);
        ImGui::SetNextWindowPos(ImVec2(0, 0));
        ImGui::SetNextWindowSize(size);
        ImGui::PushStyleVar(ImGuiStyleVar_WindowPadding, ImVec2(0, 0));
        ImGui::PushStyleVar(ImGuiStyleVar_WindowBorderSize, 0);
        ImGui::PushStyleVar(ImGuiStyleVar_WindowRounding, 0);
        ImGui::PushStyleColor(ImGuiCol_WindowBg, ImVec4(0.035f, 0.051f, 0.09f, 1.0f));
        ImGui::Begin("##rlph_hub", nullptr, ImGuiWindowFlags_NoDecoration | ImGuiWindowFlags_NoMove |
                                                ImGuiWindowFlags_NoSavedSettings | ImGuiWindowFlags_NoScrollWithMouse |
                                                ImGuiWindowFlags_NoNav);
        if (srv_) {
            ImGui::Image((ImTextureID)srv_, size);
        } else {
            const char* msg = status_.c_str();
            ImVec2 ts = ImGui::CalcTextSize(msg);
            ImGui::SetCursorPos(ImVec2((size.x - ts.x) / 2, (size.y - ts.y) / 2));
            ImGui::TextUnformatted(msg);
        }
        ImGui::End();
        ImGui::PopStyleColor();
        ImGui::PopStyleVar(3);
        if (connected_) ForwardInput(io);
    }

private:
    std::thread worker_, sender_;
    std::atomic<bool> stop_{false}, connected_{false}, wantOpen_{false}, workerBusy_{false};
    std::string pendingPage_;
    std::string status_ = "Loading RL Practice Hub...";
    HINTERNET session_ = nullptr, conn_ = nullptr, ws_ = nullptr;
    std::mutex wsMu_;
    // outgoing messages (input is sent from the render thread; never block it)
    std::mutex sendMu_;
    std::condition_variable sendCv_;
    std::deque<std::string> queue_;
    std::string pendingMove_;
    // latest decoded frame
    std::mutex frameMu_;
    std::vector<unsigned char> frame_;
    UINT frameW_ = 0, frameH_ = 0;
    bool frameNew_ = false;
    // GPU
    ID3D11Texture2D* tex_ = nullptr;
    ID3D11ShaderResourceView* srv_ = nullptr;
    UINT texW_ = 0, texH_ = 0;
    // page size (CSS px = screen px / scale_)
    int screenW_ = 0, screenH_ = 0;
    float scale_ = 1.0f;
    // input state
    ImVec2 lastMouse_{-1, -1};
    WORD padPrev_[4]{};
    ULONGLONG padMissingAt_[4]{};
    ULONGLONG stickAt_ = 0;
    ULONGLONG escSentAt_ = 0;

    // ------------------------------------------------------------------ connection
    void EnsureWorker() {
        if (workerBusy_.exchange(true)) return;
        if (worker_.joinable()) worker_.join();
        worker_ = std::thread([this] { Run(); workerBusy_ = false; });
        if (!sender_.joinable()) sender_ = std::thread([this] { SendLoop(); });
    }

    static bool Post(const wchar_t* path, const std::string& body, std::string& out) {
        bool ok = false;
        HINTERNET s = WinHttpOpen(L"RLPracticeHubInGame/1.0", WINHTTP_ACCESS_TYPE_NO_PROXY, WINHTTP_NO_PROXY_NAME,
                                  WINHTTP_NO_PROXY_BYPASS, 0);
        if (!s) return false;
        WinHttpSetTimeouts(s, 1500, 1500, 10000, 15000);
        HINTERNET c = WinHttpConnect(s, L"127.0.0.1", 47561, 0);
        HINTERNET r = c ? WinHttpOpenRequest(c, L"POST", path, nullptr, WINHTTP_NO_REFERER, WINHTTP_DEFAULT_ACCEPT_TYPES, 0)
                        : nullptr;
        if (r && WinHttpSendRequest(r, L"Content-Type: application/json\r\n", (DWORD)-1L, (LPVOID)body.data(),
                                    (DWORD)body.size(), (DWORD)body.size(), 0) &&
            WinHttpReceiveResponse(r, nullptr)) {
            DWORD avail = 0;
            while (WinHttpQueryDataAvailable(r, &avail) && avail) {
                std::string buf(avail, '\0');
                DWORD got = 0;
                if (!WinHttpReadData(r, buf.data(), avail, &got)) break;
                out.append(buf.data(), got);
            }
            ok = true;
        }
        if (r) WinHttpCloseHandle(r);
        if (c) WinHttpCloseHandle(c);
        WinHttpCloseHandle(s);
        return ok;
    }

    void Log(const std::string& s) { if (logLine) logLine(s); }

    // the worker: ask the app for the page, connect, then read messages until the connection drops
    void Run() {
        CoInitializeEx(nullptr, COINIT_MULTITHREADED);
        std::string out;
        char body[96];
        if (screenW_ <= 0) { screenW_ = GetSystemMetrics(SM_CXSCREEN); screenH_ = GetSystemMetrics(SM_CYSCREEN); }
        snprintf(body, sizeof body, R"({"w":%d,"h":%d})", CssW(), CssH());
        bool ok = Post(L"/api/ingame/start", body, out);
        if (!ok && launchApp && launchApp()) {               // the app isn't running: start it and wait
            status_ = "Starting RL Practice Hub...";
            for (int i = 0; i < 40 && !ok && !stop_; i++) {
                std::this_thread::sleep_for(std::chrono::milliseconds(500));
                out.clear();
                ok = Post(L"/api/ingame/start", body, out);
            }
        }
        Json j = ok ? Json::parse(out) : Json();
        std::string ws = j["ws"].str();
        if (!ok || !j["ok"].truthy() || ws.rfind("ws://", 0) != 0 || !OpenWs(ws)) {
            Log("in-game hub unavailable (" + (ok ? j["error"].str() : std::string("app not running")) + "), using the hub window");
            if (wantOpen_ && fallback) fallback();
            wantOpen_ = false;
            if (open && onGameThread) onGameThread([this] { CloseMenu(); });
            CoUninitialize();
            return;
        }
        connected_ = true;
        Log("in-game hub connected");
        Send(R"({"id":1,"method":"Runtime.enable"})");
        Send(R"({"id":2,"method":"Runtime.addBinding","params":{"name":"rlph"}})");
        Send(R"({"id":3,"method":"Page.enable"})");
        SendMetrics();
        // fresh page load so every page script sees window.rlph from the start
        if (pendingPage_.empty()) pendingPage_ = PathOf(j["url"].str());
        if (pendingPage_.empty() || pendingPage_ == "/") pendingPage_ = "/game.html";
        ApplyPage(true);
        if (wantOpen_) {
            if (open) OnOpen();
            else OpenMenu();
        }
        ReadLoop();
        connected_ = false;
        CloseWs();
        Log("in-game hub disconnected");
        CoUninitialize();
    }

    static std::string PathOf(const std::string& url) {
        auto p = url.find("//");
        p = p == std::string::npos ? std::string::npos : url.find('/', p + 2);
        return p == std::string::npos ? "" : url.substr(p);
    }

    void ApplyPage(bool reload = false) {
        if (pendingPage_.empty() && !reload) return;
        std::string page = pendingPage_.empty() ? "/game.html" : pendingPage_;
        pendingPage_.clear();
        if (reload) Send(R"({"id":4,"method":"Page.navigate","params":{"url":"http://127.0.0.1:47561)" + Esc(page) + R"("}})");
        else Eval("if(location.pathname!==" + Quote(page) + ")location.href=" + Quote(page));
    }

    bool OpenWs(const std::string& url) {
        // ws://127.0.0.1:47562/devtools/page/<id>
        std::string rest = url.substr(5);
        auto slash = rest.find('/');
        std::string hostport = rest.substr(0, slash), path = rest.substr(slash);
        auto colon = hostport.rfind(':');
        INTERNET_PORT port = (INTERNET_PORT)std::atoi(hostport.substr(colon + 1).c_str());
        std::wstring wpath(path.begin(), path.end());
        std::lock_guard<std::mutex> g(wsMu_);
        session_ = WinHttpOpen(L"RLPracticeHubInGame/1.0", WINHTTP_ACCESS_TYPE_NO_PROXY, WINHTTP_NO_PROXY_NAME,
                               WINHTTP_NO_PROXY_BYPASS, 0);
        if (!session_) return false;
        conn_ = WinHttpConnect(session_, L"127.0.0.1", port, 0);
        HINTERNET req = conn_ ? WinHttpOpenRequest(conn_, L"GET", wpath.c_str(), nullptr, WINHTTP_NO_REFERER,
                                                   WINHTTP_DEFAULT_ACCEPT_TYPES, 0) : nullptr;
        if (!req) return false;
        WinHttpSetOption(req, WINHTTP_OPTION_UPGRADE_TO_WEB_SOCKET, nullptr, 0);
        if (!WinHttpSendRequest(req, WINHTTP_NO_ADDITIONAL_HEADERS, 0, nullptr, 0, 0, 0) ||
            !WinHttpReceiveResponse(req, nullptr)) {
            WinHttpCloseHandle(req);
            return false;
        }
        ws_ = WinHttpWebSocketCompleteUpgrade(req, 0);
        WinHttpCloseHandle(req);
        return ws_ != nullptr;
    }

    void CloseWs() {
        std::lock_guard<std::mutex> g(wsMu_);
        if (ws_) { WinHttpWebSocketClose(ws_, WINHTTP_WEB_SOCKET_SUCCESS_CLOSE_STATUS, nullptr, 0); WinHttpCloseHandle(ws_); ws_ = nullptr; }
        if (conn_) { WinHttpCloseHandle(conn_); conn_ = nullptr; }
        if (session_) { WinHttpCloseHandle(session_); session_ = nullptr; }
    }

    void ReadLoop() {
        std::vector<char> buf(1 << 16);
        std::string msg;
        while (!stop_) {
            DWORD got = 0;
            WINHTTP_WEB_SOCKET_BUFFER_TYPE type;
            HINTERNET ws = ws_;
            if (!ws || WinHttpWebSocketReceive(ws, buf.data(), (DWORD)buf.size(), &got, &type) != NO_ERROR) return;
            if (type == WINHTTP_WEB_SOCKET_CLOSE_BUFFER_TYPE) return;
            msg.append(buf.data(), got);
            if (type == WINHTTP_WEB_SOCKET_UTF8_FRAGMENT_BUFFER_TYPE || type == WINHTTP_WEB_SOCKET_BINARY_FRAGMENT_BUFFER_TYPE)
                continue;
            OnMessage(msg);
            msg.clear();
        }
    }

    void OnMessage(const std::string& text) {
        // frames are large: look at the method first without parsing everything twice
        if (text.find("\"Page.screencastFrame\"") != std::string::npos) {
            Json j = Json::parse(text);
            const Json& p = j["params"];
            Send(R"({"id":5,"method":"Page.screencastFrameAck","params":{"sessionId":)" + std::to_string((long long)p["sessionId"].n) + "}}");
            Decode(p["data"].str());
            return;
        }
        if (text.find("\"id\":21,") != std::string::npos || text.rfind("{\"id\":21", 0) == 0) {   // captureScreenshot
            Json j = Json::parse(text);
            Decode(j["result"]["data"].str());
            return;
        }
        if (text.find("\"Runtime.bindingCalled\"") != std::string::npos) {
            Json j = Json::parse(text);
            if (j["params"]["name"].str() != "rlph") return;
            std::string what = j["params"]["payload"].str();
            if (!onGameThread) return;
            if (what == "show") { wantOpen_ = true; onGameThread([this] { if (!open) OpenMenu(); }); }
            else if (what == "hide") { wantOpen_ = false; onGameThread([this] { if (open) CloseMenu(); }); }
            else if (what == "freeplay") {
                wantOpen_ = false;
                onGameThread([this] { if (open) CloseMenu(); if (command) command("load_freeplay"); });
            }
        }
    }

    void OpenMenu() {
        if (!onGameThread) return;
        onGameThread([this] { if (!open && wantOpen_ && command) command(std::string("togglemenu ") + kMenu); });
    }
    void CloseMenu() {
        if (!onGameThread) return;
        onGameThread([this] { if (open && command) command(std::string("togglemenu ") + kMenu); });
    }

    // ------------------------------------------------------------------ sending
    void Send(const std::string& s) {
        { std::lock_guard<std::mutex> g(sendMu_); queue_.push_back(s); }
        sendCv_.notify_one();
    }
    void SendMove(const std::string& s) {     // only the newest mouse position matters
        { std::lock_guard<std::mutex> g(sendMu_); pendingMove_ = s; }
        sendCv_.notify_one();
    }
    void SendLoop() {
        int nextId = 100;
        while (!stop_) {
            std::string s;
            {
                std::unique_lock<std::mutex> l(sendMu_);
                sendCv_.wait(l, [this] { return stop_ || !queue_.empty() || !pendingMove_.empty(); });
                if (stop_) return;
                if (!pendingMove_.empty()) { s = pendingMove_; pendingMove_.clear(); }
                else { s = queue_.front(); queue_.pop_front(); }
            }
            // input messages get a fresh id (the answers aren't needed)
            if (s.rfind("{\"method\"", 0) == 0) s = "{\"id\":" + std::to_string(nextId++) + "," + s.substr(1);
            std::lock_guard<std::mutex> g(wsMu_);
            if (ws_) WinHttpWebSocketSend(ws_, WINHTTP_WEB_SOCKET_UTF8_MESSAGE_BUFFER_TYPE, (PVOID)s.data(), (DWORD)s.size());
        }
    }

    static std::string Esc(const std::string& s) {
        std::string o;
        for (unsigned char c : s) {
            if (c == '"' || c == '\\') { o += '\\'; o += (char)c; }
            else if (c < 0x20) { char b[8]; snprintf(b, sizeof b, "\\u%04x", c); o += b; }
            else o += (char)c;
        }
        return o;
    }
    static std::string Quote(const std::string& s) {   // a JS string literal
        std::string o = "'";
        for (char c : s) { if (c == '\'' || c == '\\') o += '\\'; o += c; }
        return o + "'";
    }
    void Eval(const std::string& js) {
        Send(R"({"method":"Runtime.evaluate","params":{"expression":")" + Esc(js) + R"("}})");
    }

    int CssW() const { return (int)(screenW_ / scale_ + 0.5f); }
    int CssH() const { return (int)(screenH_ / scale_ + 0.5f); }
    void SendMetrics() {
        char b[256];
        snprintf(b, sizeof b, R"({"id":6,"method":"Emulation.setDeviceMetricsOverride","params":{"width":%d,"height":%d,"deviceScaleFactor":%.3f,"mobile":false}})",
                 CssW(), CssH(), scale_);
        Send(b);
    }
    // the hub is laid out for about 1080 lines: bigger screens scale it up (sharp, not stretched)
    void CheckSize(ImVec2 size) {
        int w = (int)size.x, h = (int)size.y;
        if (w <= 0 || h <= 0 || (w == screenW_ && h == screenH_)) return;
        screenW_ = w; screenH_ = h;
        scale_ = h > 1200 ? std::min(2.0f, h / 1080.0f) : 1.0f;
        if (connected_) SendMetrics();
    }

    // ------------------------------------------------------------------ frames
    void Decode(const std::string& b64) {
        if (b64.empty()) return;
        DWORD n = 0;
        if (!CryptStringToBinaryA(b64.data(), (DWORD)b64.size(), CRYPT_STRING_BASE64, nullptr, &n, nullptr, nullptr)) return;
        std::vector<BYTE> jpg(n);
        if (!CryptStringToBinaryA(b64.data(), (DWORD)b64.size(), CRYPT_STRING_BASE64, jpg.data(), &n, nullptr, nullptr)) return;
        IWICImagingFactory* f = nullptr;
        IWICStream* st = nullptr;
        IWICBitmapDecoder* dec = nullptr;
        IWICBitmapFrameDecode* fr = nullptr;
        IWICFormatConverter* cv = nullptr;
        if (SUCCEEDED(CoCreateInstance(CLSID_WICImagingFactory, nullptr, CLSCTX_INPROC_SERVER, IID_PPV_ARGS(&f))) &&
            SUCCEEDED(f->CreateStream(&st)) && SUCCEEDED(st->InitializeFromMemory(jpg.data(), n)) &&
            SUCCEEDED(f->CreateDecoderFromStream(st, nullptr, WICDecodeMetadataCacheOnDemand, &dec)) &&
            SUCCEEDED(dec->GetFrame(0, &fr)) && SUCCEEDED(f->CreateFormatConverter(&cv)) &&
            SUCCEEDED(cv->Initialize(fr, GUID_WICPixelFormat32bppBGRA, WICBitmapDitherTypeNone, nullptr, 0,
                                     WICBitmapPaletteTypeCustom))) {
            UINT w = 0, h = 0;
            cv->GetSize(&w, &h);
            std::vector<unsigned char> px((size_t)w * h * 4);
            if (SUCCEEDED(cv->CopyPixels(nullptr, w * 4, (UINT)px.size(), px.data()))) {
                std::lock_guard<std::mutex> g(frameMu_);
                frame_.swap(px);
                frameW_ = w; frameH_ = h;
                frameNew_ = true;
            }
        }
        for (IUnknown* u : std::initializer_list<IUnknown*>{cv, fr, dec, st, f})
            if (u) u->Release();
    }

    void ReleaseTexture() {
        if (srv_) { srv_->Release(); srv_ = nullptr; }
        if (tex_) { tex_->Release(); tex_ = nullptr; }
        texW_ = texH_ = 0;
    }

    // render thread: copy the newest frame into a texture on the game's own D3D11 device
    void UploadFrame() {
        std::lock_guard<std::mutex> g(frameMu_);
        if (!frameNew_ || frame_.empty()) return;
        frameNew_ = false;
        // BakkesMod's ImGui font texture is a D3D11 shader resource view on the game's device
        auto* font = (ID3D11ShaderResourceView*)ImGui::GetIO().Fonts->TexID;
        if (!font) return;
        ID3D11Device* dev = nullptr;
        font->GetDevice(&dev);
        if (!dev) return;
        if (!tex_ || texW_ != frameW_ || texH_ != frameH_) {
            ReleaseTexture();
            D3D11_TEXTURE2D_DESC d{};
            d.Width = frameW_; d.Height = frameH_; d.MipLevels = 1; d.ArraySize = 1;
            d.Format = DXGI_FORMAT_B8G8R8A8_UNORM; d.SampleDesc.Count = 1;
            d.Usage = D3D11_USAGE_DEFAULT; d.BindFlags = D3D11_BIND_SHADER_RESOURCE;
            if (SUCCEEDED(dev->CreateTexture2D(&d, nullptr, &tex_)) &&
                SUCCEEDED(dev->CreateShaderResourceView(tex_, nullptr, &srv_))) {
                texW_ = frameW_; texH_ = frameH_;
            } else {
                ReleaseTexture();
            }
        }
        if (tex_) {
            ID3D11DeviceContext* ctx = nullptr;
            dev->GetImmediateContext(&ctx);
            if (ctx) { ctx->UpdateSubresource(tex_, 0, nullptr, frame_.data(), frameW_ * 4, 0); ctx->Release(); }
        }
        dev->Release();
    }

    // ------------------------------------------------------------------ input
    void Mouse(const char* type, float x, float y, const char* button, int clicks, float dy = 0) {
        char b[320];
        snprintf(b, sizeof b, R"({"method":"Input.dispatchMouseEvent","params":{"type":"%s","x":%.1f,"y":%.1f,"button":"%s","clickCount":%d,"deltaX":0,"deltaY":%.1f}})",
                 type, x / scale_, y / scale_, button, clicks, dy);
        if (!strcmp(type, "mouseMoved")) SendMove(b); else Send(b);
    }

    void Key(const char* type, int vk, const char* key, const char* code, const char* text = nullptr) {
        char b[320];
        if (text)
            snprintf(b, sizeof b, R"({"method":"Input.dispatchKeyEvent","params":{"type":"%s","windowsVirtualKeyCode":%d,"key":"%s","code":"%s","text":"%s"}})",
                     type, vk, key, code, text);
        else
            snprintf(b, sizeof b, R"({"method":"Input.dispatchKeyEvent","params":{"type":"%s","windowsVirtualKeyCode":%d,"key":"%s","code":"%s"}})",
                     type, vk, key, code);
        Send(b);
    }

    void Pad(const char* b) { Eval(std::string("window.rlphPad&&rlphPad('") + b + "')"); }

    void ForwardInput(ImGuiIO& io) {
        if (io.MousePos.x != lastMouse_.x || io.MousePos.y != lastMouse_.y) {
            lastMouse_ = io.MousePos;
            if (io.MousePos.x >= 0) Mouse("mouseMoved", io.MousePos.x, io.MousePos.y, "none", 0);
        }
        static const char* names[3] = {"left", "right", "middle"};
        for (int i = 0; i < 3; i++) {
            if (ImGui::IsMouseClicked(i)) Mouse("mousePressed", io.MousePos.x, io.MousePos.y, names[i], ImGui::IsMouseDoubleClicked(i) ? 2 : 1);
            if (ImGui::IsMouseReleased(i)) Mouse("mouseReleased", io.MousePos.x, io.MousePos.y, names[i], 1);
        }
        if (io.MouseWheel != 0) Mouse("mouseWheel", io.MousePos.x, io.MousePos.y, "none", 0, -io.MouseWheel * 120);

        struct K { int vk; const char* key; const char* code; const char* text; };
        static const K keys[] = {
            {VK_RETURN, "Enter", "Enter", "\\r"}, {VK_ESCAPE, "Escape", "Escape", nullptr}, {VK_TAB, "Tab", "Tab", nullptr},
            {VK_BACK, "Backspace", "Backspace", nullptr}, {VK_DELETE, "Delete", "Delete", nullptr},
            {VK_LEFT, "ArrowLeft", "ArrowLeft", nullptr}, {VK_RIGHT, "ArrowRight", "ArrowRight", nullptr},
            {VK_UP, "ArrowUp", "ArrowUp", nullptr}, {VK_DOWN, "ArrowDown", "ArrowDown", nullptr},
            {VK_HOME, "Home", "Home", nullptr}, {VK_END, "End", "End", nullptr},
            {VK_PRIOR, "PageUp", "PageUp", nullptr}, {VK_NEXT, "PageDown", "PageDown", nullptr}};
        for (const K& k : keys) {
            if (ImGui::IsKeyPressed(k.vk, true)) {
                Key(k.text ? "keyDown" : "rawKeyDown", k.vk, k.key, k.code, k.text);
                if (k.vk == VK_ESCAPE) escSentAt_ = GetTickCount64();
            }
            if (ImGui::IsKeyReleased(k.vk)) Key("keyUp", k.vk, k.key, k.code);
        }
        // letters and digits as key presses too (shortcuts like Q / E for tabs); their text still goes
        // through Input.insertText below, so a rawKeyDown here doesn't type twice
        for (int vk = '0'; vk <= 'Z'; vk++) {
            if (vk > '9' && vk < 'A') continue;
            const bool letter = vk >= 'A';
            char key[2] = {(char)(letter && !io.KeyShift ? vk + 32 : vk), 0};
            char code[8];
            snprintf(code, sizeof code, letter ? "Key%c" : "Digit%c", (char)vk);
            if (ImGui::IsKeyPressed(vk, true)) Key("rawKeyDown", vk, key, code);
            if (ImGui::IsKeyReleased(vk)) Key("keyUp", vk, key, code);
        }
        for (int i = 0; i < io.InputQueueCharacters.Size; i++) {
            unsigned c = io.InputQueueCharacters[i];
            if (c < 0x20 || c == 0x7F) continue;
            std::string u8;
            if (c < 0x80) u8 += (char)c;
            else if (c < 0x800) { u8 += (char)(0xC0 | (c >> 6)); u8 += (char)(0x80 | (c & 0x3F)); }
            else { u8 += (char)(0xE0 | (c >> 12)); u8 += (char)(0x80 | ((c >> 6) & 0x3F)); u8 += (char)(0x80 | (c & 0x3F)); }
            Send(R"({"method":"Input.insertText","params":{"text":")" + Esc(u8) + R"("}})");
        }
        PollPads();
    }

    void PollPads() {
        static const struct { WORD bit; const char* name; } map[] = {
            {XINPUT_GAMEPAD_A, "a"}, {XINPUT_GAMEPAD_B, "b"}, {XINPUT_GAMEPAD_X, "x"}, {XINPUT_GAMEPAD_Y, "y"},
            {XINPUT_GAMEPAD_LEFT_SHOULDER, "lb"}, {XINPUT_GAMEPAD_RIGHT_SHOULDER, "rb"},
            {XINPUT_GAMEPAD_START, "start"}, {XINPUT_GAMEPAD_BACK, "back"},
            {XINPUT_GAMEPAD_DPAD_UP, "up"}, {XINPUT_GAMEPAD_DPAD_DOWN, "down"},
            {XINPUT_GAMEPAD_DPAD_LEFT, "left"}, {XINPUT_GAMEPAD_DPAD_RIGHT, "right"}};
        ULONGLONG now = GetTickCount64();
        for (DWORD i = 0; i < 4; i++) {
            if (padMissingAt_[i] && now - padMissingAt_[i] < 1000) continue;   // empty slots are slow to ask about
            XINPUT_STATE st{};
            if (XInputGetState(i, &st) != ERROR_SUCCESS) { padPrev_[i] = 0; padMissingAt_[i] = now; continue; }
            padMissingAt_[i] = 0;
            WORD b = st.Gamepad.wButtons, prev = padPrev_[i];
            padPrev_[i] = b;
            for (auto& m : map)
                if ((b & m.bit) && !(prev & m.bit)) Pad(m.name);
            float x = st.Gamepad.sThumbLX / 32767.0f, y = st.Gamepad.sThumbLY / 32767.0f;
            if ((std::abs(x) > 0.6f || std::abs(y) > 0.6f) && now - stickAt_ > 220) {
                stickAt_ = now;
                Pad(std::abs(x) > std::abs(y) ? (x < 0 ? "left" : "right") : (y > 0 ? "up" : "down"));
            }
        }
    }
};
