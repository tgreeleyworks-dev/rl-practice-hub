// RL Practice Hub host plugin for BakkesMod.
//
// Lets RL Practice Hub host a LAN match on ANY map (Rocket Plugin's list only has some of them).
// The app writes %LOCALAPPDATA%\RLBot5\lan-run\host-request.txt:
//     id=<number>
//     map=<map file name without .upk, e.g. Farm_P>
//     game=<one of the game classes below>
// and this plugin loads that map as a LAN listen server (the same way Rocket Plugin hosts), then writes
// host-result.txt with the same id. It accepts nothing else: no free-form console commands, no network.
#include <algorithm>
#include <cstdlib>
#include <filesystem>
#include <fstream>
#include <map>
#include <regex>
#include <set>
#include <sstream>
#include <string>

#include "bakkesmod/plugin/bakkesmodplugin.h"

namespace fs = std::filesystem;

class RLPracticeHubHost : public BakkesMod::Plugin::BakkesModPlugin {
public:
    void onLoad() override {
        const char* local = std::getenv("LOCALAPPDATA");
        if (!local) return;
        dir_ = fs::path(local) / "RLBot5" / "lan-run";
        // ignore a request left over from before the game started
        lastId_ = ReadKv(dir_ / "host-request.txt")["id"];
        cvarManager->log("RL Practice Hub host plugin loaded");
        Poll();
    }

    void onUnload() override { stopped_ = true; }

private:
    fs::path dir_;
    std::string lastId_;
    bool stopped_ = false;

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

    void Result(const std::string& id, bool ok, const std::string& msg) {
        fs::path tmp = dir_ / "host-result.tmp";
        {
            std::ofstream f(tmp, std::ios::trunc);
            f << "id=" << id << "\nok=" << (ok ? 1 : 0) << "\nmsg=" << msg << "\n";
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

    void Check() {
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

        const std::string cmd = "start " + map + "?Game=" + game +
            "?GameTags=BotsNone,PlayerCount8?NumPublicConnections=10?NumOpenPublicConnections=10?Lan?Listen";
        cvarManager->log("hosting: " + cmd);
        gameWrapper->ExecuteUnrealCommand(cmd);
        Result(id, true, "loading " + map);
    }
};

BAKKESMOD_PLUGIN(RLPracticeHubHost, "RL Practice Hub host", "1.0", 0)
