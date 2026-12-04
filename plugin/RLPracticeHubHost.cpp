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
#include "career_ui.h"

namespace fs = std::filesystem;

// Also draws the in-game career menu (career_ui.h): F7 by default (if F7 is free), the console command
// "rlph_career", or RL Practice Hub's Career button (it writes lan-run\career-open.txt).
class RLPracticeHubHost : public BakkesMod::Plugin::BakkesModPlugin, public BakkesMod::Plugin::PluginWindow {
public:
    void onLoad() override {
        const char* local = std::getenv("LOCALAPPDATA");
        if (!local) return;
        dir_ = fs::path(local) / "RLBot5" / "lan-run";
        // ignore requests left over from before the game started
        lastId_ = ReadKv(dir_ / "host-request.txt")["id"];
        lastOpen_ = ReadKv(dir_ / "career-open.txt")["id"];
        {   // the app's "Play career" started the game a moment ago: open the menu once the game is up
            std::error_code ec;
            auto t = fs::last_write_time(dir_ / "career-open.txt", ec);
            if (!ec && fs::file_time_type::clock::now() - t < std::chrono::minutes(3)) lastOpen_.clear();
        }
        cvarManager->registerNotifier("rlph_career", [this](std::vector<std::string>) {
            if (!ui_.open) cvarManager->executeCommand("togglemenu " + GetMenuName(), false);
        }, "Open the RL Practice Hub career menu", PERMISSION_ALL);
        if (cvarManager->getBindStringForKey("F7").empty()) cvarManager->setBind("F7", "togglemenu " + GetMenuName());
        ui_.Start(dir_);
        cvarManager->log("RL Practice Hub plugin loaded (career menu: F7 or rlph_career)");
        Poll();
    }

    void onUnload() override {
        stopped_ = true;
        ui_.Stop();
    }

    // ---- PluginWindow (BakkesMod's ImGui overlay)
    void Render() override {
        bool keep = true;
        ui_.Render(keep);
        if (!keep) cvarManager->executeCommand("togglemenu " + GetMenuName(), false);
    }
    std::string GetMenuName() override { return "rlphcareer"; }
    std::string GetMenuTitle() override { return "RL Practice Hub Career"; }
    void SetImGuiContext(uintptr_t ctx) override { ImGui::SetCurrentContext(reinterpret_cast<ImGuiContext*>(ctx)); }
    bool ShouldBlockInput() override { return ImGui::GetIO().WantCaptureMouse || ImGui::GetIO().WantCaptureKeyboard; }
    bool IsActiveOverlay() override { return true; }
    void OnOpen() override { ui_.open = true; ui_.Wake(); }
    void OnClose() override { ui_.open = false; }

private:
    CareerUI ui_;
    std::string lastOpen_;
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
        // the career menu asked to open/close itself (after Play, or when a game ends), or the app's Career button
        bool toggle = ui_.wantToggle.exchange(false);
        std::string openId = ReadKv(dir_ / "career-open.txt")["id"];
        if (!openId.empty() && openId != lastOpen_) {
            lastOpen_ = openId;
            toggle = toggle || !ui_.open;
        }
        if (toggle) cvarManager->executeCommand("togglemenu " + GetMenuName(), false);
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

BAKKESMOD_PLUGIN(RLPracticeHubHost, "RL Practice Hub host", "1.1", 0)
