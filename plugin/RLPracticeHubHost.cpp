// RL Practice Hub host plugin for BakkesMod.
//
// Lets RL Practice Hub host a LAN match on ANY map (Rocket Plugin's list only has some of them).
// The app writes %LOCALAPPDATA%\RLBot5\lan-run\host-request.txt:
//     id=<number>
//     map=<map file name without .upk, e.g. Farm_P>
//     game=<one of the game classes below>
// and this plugin loads that map as a LAN listen server (the same way Rocket Plugin hosts), then writes
// host-result.txt with the same id: ok=1 when the command ran, then ready=1 once that map is loaded and its
// match exists (the app adds bots only then; adding them during the load makes RLBot load its own offline
// copy). It accepts nothing else: no free-form console commands, no network.
#include <algorithm>
#include <cctype>
#include <cstdlib>
#include <filesystem>
#include <fstream>
#include <map>
#include <regex>
#include <set>
#include <sstream>
#include <string>

#include "bakkesmod/plugin/bakkesmodplugin.h"
#include "bakkesmod/plugin/pluginwindow.h"
#include "career_launcher.h"
#include "ingame_ui.h"

namespace fs = std::filesystem;

// Also draws RL Practice Hub's hub inside the game (ingame_ui.h): a front menu (Career, Free Play, Play with
// Friends) that opens by itself when the app started the game, and F9 / "rlph_career" any time. If it can't
// be drawn in the game, F9 opens the app's separate full-screen hub window instead (career_launcher.h).
class RLPracticeHubHost : public BakkesMod::Plugin::BakkesModPlugin, public BakkesMod::Plugin::PluginWindow {
public:
    void onLoad() override {
        const char* local = std::getenv("LOCALAPPDATA");
        if (!local) return;
        dir_ = fs::path(local) / "RLBot5" / "lan-run";
        // ignore requests left over from before the game started
        lastId_ = ReadKv(dir_ / "host-request.txt")["id"];
        career_.Start(dir_);
        RestoreBindsFromBackup();
        ui_.onGameThread = [this](std::function<void()> fn) {
            if (!stopped_) gameWrapper->Execute([this, fn](GameWrapper*) { if (!stopped_) fn(); });
        };
        ui_.command = [this](const std::string& c) { cvarManager->executeCommand(c, false); };
        ui_.logLine = [this](const std::string& s) {
            if (!stopped_) gameWrapper->Execute([this, s](GameWrapper*) { cvarManager->log(s); });
        };
        ui_.launchApp = [this] { return career_.Launch(false); };
        ui_.fallback = [this] { career_.Open(); };
        cvarManager->registerNotifier("rlph_career", [this](std::vector<std::string>) { ui_.Toggle(); },
                                      "Open or close the RL Practice Hub hub", PERMISSION_ALL);
        // F9, unless the player bound it to something else. Up to 1.5 the hub was on F7, which is a common
        // screenshot key: take that bind back (only if it's still ours).
        std::string f7 = cvarManager->getBindStringForKey("F7");
        if (f7 == "rlph_career" || f7 == "togglemenu rlphcareer") cvarManager->removeBind("F7");
        if (cvarManager->getBindStringForKey("F9").empty()) cvarManager->setBind("F9", "rlph_career");
        cvarManager->log("RL Practice Hub plugin loaded (hub: F9 or rlph_career)");
        // started from RL Practice Hub (it launches the game with -rlbot): open the front menu once the game is up
        if (wcsstr(GetCommandLineW(), L"-rlbot") && GameAgeSeconds() < 240)
            gameWrapper->SetTimeout([this](GameWrapper*) { if (!stopped_) ui_.Show("/game.html"); }, 4.0f);
        Poll();
    }

    void onUnload() override {
        RestoreBinds();
        stopped_ = true;
        ui_.Stop();
        career_.Stop();
    }

    // ---- PluginWindow (BakkesMod's ImGui overlay): the hub, full screen
    void Render() override { ui_.Render(); }
    std::string GetMenuName() override { return InGameUI::kMenu; }
    std::string GetMenuTitle() override { return "RL Practice Hub"; }
    void SetImGuiContext(uintptr_t ctx) override { ImGui::SetCurrentContext(reinterpret_cast<ImGuiContext*>(ctx)); }
    bool ShouldBlockInput() override { return true; }
    bool IsActiveOverlay() override { return true; }
    void OnOpen() override {
        ui_.OnOpen();
        if (!stopped_) gameWrapper->Execute([this](GameWrapper*) { if (!stopped_) SuspendBinds(); });
    }
    void OnClose() override {
        ui_.OnClose();
        if (!stopped_) gameWrapper->Execute([this](GameWrapper*) { RestoreBinds(); });
    }

private:
    CareerLauncher career_;
    InGameUI ui_;

    // ---- BakkesMod's own binds are off while the hub is open: the hub uses the d-pad, arrows, digits, letters
    // and PageUp / PageDown itself, and those keys often run training-pack or menu binds. Function keys stay
    // (F9 closes the hub, F2 / F6 are BakkesMod's). The suspended binds are also written to a file, so a
    // crash with the hub open doesn't lose them: the next load puts them back.
    std::vector<std::pair<std::string, std::string>> suspended_;

    fs::path BindsBackup() { return gameWrapper->GetDataFolder() / "rlph_suspended_binds.txt"; }

    static const std::vector<std::string>& HubKeys() {
        static std::vector<std::string> keys = [] {
            std::vector<std::string> k = {"XboxTypeS_DPad_Up", "XboxTypeS_DPad_Down", "XboxTypeS_DPad_Left", "XboxTypeS_DPad_Right",
                "XboxTypeS_A", "XboxTypeS_B", "XboxTypeS_X", "XboxTypeS_Y", "XboxTypeS_LeftShoulder", "XboxTypeS_RightShoulder",
                "XboxTypeS_Start", "XboxTypeS_Back", "Up", "Down", "Left", "Right", "PageUp", "PageDown", "Home", "End",
                "Enter", "BackSpace", "Tab", "Delete", "SpaceBar",
                "Zero", "One", "Two", "Three", "Four", "Five", "Six", "Seven", "Eight", "Nine"};
            for (char c = 'A'; c <= 'Z'; c++) k.push_back(std::string(1, c));
            return k;
        }();
        return keys;
    }

    void SuspendBinds() {
        if (!suspended_.empty()) return;
        for (const auto& key : HubKeys()) {
            std::string cmd = cvarManager->getBindStringForKey(key);
            if (cmd.empty()) continue;
            suspended_.emplace_back(key, cmd);
            cvarManager->removeBind(key);
        }
        if (suspended_.empty()) return;
        std::ofstream f(BindsBackup(), std::ios::trunc);
        for (const auto& [k, c] : suspended_) f << k << '\t' << c << '\n';
    }

    void RestoreBinds() {
        for (const auto& [k, c] : suspended_)
            if (cvarManager->getBindStringForKey(k).empty()) cvarManager->setBind(k, c);   // unless rebound meanwhile
        suspended_.clear();
        std::error_code ec;
        fs::remove(BindsBackup(), ec);
    }

    // binds left suspended by a crash or a closed game
    void RestoreBindsFromBackup() {
        std::ifstream f(BindsBackup());
        std::string line;
        while (std::getline(f, line)) {
            auto tab = line.find('\t');
            if (tab != std::string::npos) suspended_.emplace_back(line.substr(0, tab), line.substr(tab + 1));
        }
        f.close();
        RestoreBinds();
    }

    static double GameAgeSeconds() {
        FILETIME created, exited, kernel, user, now;
        if (!GetProcessTimes(GetCurrentProcess(), &created, &exited, &kernel, &user)) return 1e9;
        GetSystemTimeAsFileTime(&now);
        auto t = [](const FILETIME& f) { return ((unsigned long long)f.dwHighDateTime << 32) | f.dwLowDateTime; };
        return (t(now) - t(created)) / 1e7;
    }
    fs::path dir_;
    std::string lastId_;
    bool stopped_ = false;
    std::string pendingId_, pendingMap_;   // waiting for this map to finish loading
    int pendingTicks_ = 0;

    static std::map<std::string, std::string> ReadKv(const fs::path& p) {
        std::map<std::string, std::string> kv;
        std::ifstream f(p);
        std::string line;
        while (std::getline(f, line)) {
            if (!line.empty() && line.back() == '\r') line.pop_back();
            auto eq = line.find('=');
            if (eq != std::string::npos) kv[line.substr(0, eq)] = line.substr(eq + 1);
        }
        return kv;
    }

    void Result(const std::string& id, bool ok, const std::string& msg, bool ready = false) {
        fs::path tmp = dir_ / "host-result.tmp";
        {
            std::ofstream f(tmp, std::ios::trunc);
            f << "id=" << id << "\nok=" << (ok ? 1 : 0) << "\nready=" << (ready ? 1 : 0) << "\nmsg=" << msg << "\n";
        }
        std::error_code ec;
        fs::rename(tmp, dir_ / "host-result.txt", ec);
    }

    void Poll() {
        if (stopped_) return;
        gameWrapper->SetTimeout([this](GameWrapper*) {
            if (stopped_) return;
            Check();
            Poll();
        }, 0.5f);
    }

    static std::string Lower(std::string s) {
        std::transform(s.begin(), s.end(), s.begin(), [](unsigned char c) { return (char)std::tolower(c); });
        return s;
    }

    void CheckLoaded() {
        if (pendingId_.empty()) return;
        // at least 1.5 s after the command (the old map is still up at first), then the new map + its match
        if (++pendingTicks_ >= 3 && Lower(gameWrapper->GetCurrentMap()) == Lower(pendingMap_) &&
            gameWrapper->IsInGame() && !gameWrapper->GetGameEventAsServer().IsNull()) {
            Result(pendingId_, true, "loaded " + pendingMap_, true);
            pendingId_.clear();
        } else if (pendingTicks_ > 240) {   // 2 minutes
            Result(pendingId_, false, "the map didn't finish loading");
            pendingId_.clear();
        }
    }

    void Check() {
        CheckLoaded();
        auto kv = ReadKv(dir_ / "host-request.txt");
        const std::string id = kv["id"];
        if (id.empty() || id == lastId_) return;
        lastId_ = id;

        static const std::set<std::string> games = {
            "TAGame.GameInfo_Soccar_TA", "TAGame.GameInfo_Basketball_TA", "TAGame.GameInfo_Hockey_TA",
            "TAGame.GameInfo_Breakout_TA", "TAGame.GameInfo_Items_TA", "TAGame.GameInfo_GodBall_TA",
            "TAGame.GameInfo_Football_TA"};
        static const std::regex mapName("^[A-Za-z0-9_]{1,64}$");
        const std::string map = kv["map"], game = kv["game"];
        if (!std::regex_match(map, mapName)) return Result(id, false, "bad map name");
        if (!games.count(game)) return Result(id, false, "bad game mode");
        if (gameWrapper->IsInOnlineGame()) return Result(id, false, "leave your online match first");

        // Same URL Rocket Plugin hosts with ("open ...?Playtest?game=..."). "start" without Playtest loaded the
        // map but the match skipped the 3-2-1 kickoff countdown.
        const std::string cmd = "open " + map + "?Playtest?game=" + game +
            "?GameTags=BotsNone,PlayerCount8?NumPublicConnections=10?NumOpenPublicConnections=10?Lan?Listen";
        cvarManager->log("hosting: " + cmd);
        gameWrapper->ExecuteUnrealCommand(cmd);
        Result(id, true, "loading " + map);
        pendingId_ = id; pendingMap_ = map; pendingTicks_ = 0;
    }
};

BAKKESMOD_PLUGIN(RLPracticeHubHost, "RL Practice Hub host", "1.6", 0)
