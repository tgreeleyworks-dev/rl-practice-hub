// Opens RL Practice Hub's full-screen career hub from inside the game (F7 / "rlph_career").
// Asks the running app over its local port; if the app isn't running, starts it with --career
// (the command line comes from lan-run\hub-command.txt, which the app writes when it starts).
#pragma once
#include <windows.h>
#include <winhttp.h>

#include <atomic>
#include <chrono>
#include <filesystem>
#include <fstream>
#include <iterator>
#include <string>
#include <thread>

class CareerLauncher {
public:
    void Start(const std::filesystem::path& run) { run_ = run; }

    // on unload: let a request in flight finish (it times out within a few seconds)
    void Stop() {
        for (int i = 0; i < 120 && busy_; i++) std::this_thread::sleep_for(std::chrono::milliseconds(50));
    }

    // Non-blocking: the request runs on its own thread so the game never stalls.
    void Open() {
        if (busy_.exchange(true)) return;
        // the game is in front; let the hub window take the foreground when it opens
        AllowSetForegroundWindow(ASFW_ANY);
        std::thread([this] {
            std::string out;
            if (!Post(L"/api/career/show", out)) Launch();
            busy_ = false;
        }).detach();
    }

private:
    std::filesystem::path run_;
    std::atomic<bool> busy_{false};
    std::chrono::steady_clock::time_point lastLaunch_{};

    static bool Post(const wchar_t* path, std::string& out) {
        bool ok = false;
        HINTERNET s = WinHttpOpen(L"RLPracticeHubCareer/1.1", WINHTTP_ACCESS_TYPE_NO_PROXY, WINHTTP_NO_PROXY_NAME,
                                  WINHTTP_NO_PROXY_BYPASS, 0);
        if (!s) return false;
        WinHttpSetTimeouts(s, 1500, 1500, 3000, 5000);
        HINTERNET c = WinHttpConnect(s, L"127.0.0.1", 47561, 0);
        HINTERNET r = c ? WinHttpOpenRequest(c, L"POST", path, nullptr, WINHTTP_NO_REFERER, WINHTTP_DEFAULT_ACCEPT_TYPES, 0)
                        : nullptr;
        if (r) {
            static const char body[] = "{}";
            if (WinHttpSendRequest(r, L"Content-Type: application/json\r\n", (DWORD)-1L, (LPVOID)body, 2, 2, 0) &&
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
            WinHttpCloseHandle(r);
        }
        if (c) WinHttpCloseHandle(c);
        WinHttpCloseHandle(s);
        return ok;
    }

public:
    // start RL Practice Hub (career: straight to its hub window; otherwise no window). False if unknown.
    bool Launch(bool career = true) {
        auto now = std::chrono::steady_clock::now();
        if (now - lastLaunch_ < std::chrono::seconds(20)) return true;   // it's already starting
        std::ifstream f(run_ / "hub-command.txt");
        std::string cmd((std::istreambuf_iterator<char>(f)), std::istreambuf_iterator<char>());
        while (!cmd.empty() && (cmd.back() == '\n' || cmd.back() == '\r' || cmd.back() == ' ')) cmd.pop_back();
        if (cmd.empty()) return false;
        for (auto pos = cmd.find(" --career"); pos != std::string::npos; pos = cmd.find(" --career")) cmd.erase(pos, 9);
        cmd += career ? " --career" : " --no-window";
        int n = MultiByteToWideChar(CP_UTF8, 0, cmd.c_str(), -1, nullptr, 0);
        std::wstring w(n, L'\0');
        MultiByteToWideChar(CP_UTF8, 0, cmd.c_str(), -1, w.data(), n);
        STARTUPINFOW si{sizeof(si)};
        PROCESS_INFORMATION pi{};
        if (!CreateProcessW(nullptr, w.data(), nullptr, nullptr, FALSE, CREATE_NO_WINDOW | DETACHED_PROCESS, nullptr,
                            nullptr, &si, &pi))
            return false;
        lastLaunch_ = now;
        AllowSetForegroundWindow(pi.dwProcessId);
        CloseHandle(pi.hThread);
        CloseHandle(pi.hProcess);
        return true;
    }
};
