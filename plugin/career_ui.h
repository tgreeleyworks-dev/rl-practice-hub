// In-game career menu: an ImGui window drawn by BakkesMod. The career itself runs in the RL Practice Hub app
// (app/career.py); this window shows its state and sends the player's choices over the app's local API
// (http://127.0.0.1:47561/api/career...). If the app isn't running, the window starts it in the background.
#pragma once
#include <windows.h>
#include <winhttp.h>

#include <atomic>
#include <chrono>
#include <condition_variable>
#include <deque>
#include <filesystem>
#include <fstream>
#include <memory>
#include <mutex>
#include <string>
#include <thread>

#include "imgui/imgui.h"
#include "json.h"

#pragma comment(lib, "winhttp.lib")

class CareerUI {
public:
    std::atomic<bool> open{false};        // window visible (BakkesMod's OnOpen/OnClose)
    std::atomic<bool> wantToggle{false};  // ask the plugin to run "togglemenu" (open after a game, close on Play)

    void Start(const std::filesystem::path& runDir) {
        run_ = runDir;
        worker_ = std::thread([this] { Loop(); });
    }
    void Stop() {
        {
            std::lock_guard<std::mutex> l(m_);
            stop_ = true;
        }
        cv_.notify_all();
        if (worker_.joinable()) worker_.join();
    }
    void Wake() { cv_.notify_all(); }

    void Render(bool& windowOpen) {
        std::shared_ptr<const Json> st;
        std::string banner;
        bool bannerErr, offline, busy;
        {
            std::lock_guard<std::mutex> l(m_);
            st = state_;
            banner = banner_;
            bannerErr = bannerErr_;
            offline = offline_;
            busy = !queue_.empty() || inFlight_;
        }
        ImGuiIO& io = ImGui::GetIO();
        ImVec2 size(io.DisplaySize.x * 0.84f, io.DisplaySize.y * 0.84f);
        ImGui::SetNextWindowSize(size, ImGuiCond_Appearing);
        ImGui::SetNextWindowPos(ImVec2(io.DisplaySize.x * 0.5f, io.DisplaySize.y * 0.5f), ImGuiCond_Appearing, ImVec2(0.5f, 0.5f));
        PushStyle();
        if (!ImGui::Begin("RL Practice Hub  |  Career", &windowOpen, ImGuiWindowFlags_NoCollapse)) {
            ImGui::End();
            PopStyle();
            return;
        }
        ImGui::SetWindowFontScale(scale_);
        if (!banner.empty()) {
            ImGui::PushStyleColor(ImGuiCol_Text, bannerErr ? Red() : Green());
            ImGui::TextWrapped("%s", banner.c_str());
            ImGui::PopStyleColor();
            ImGui::Separator();
        }
        if (!st || !st->ok()) {
            ImGui::Spacing();
            if (offline) {
                ImGui::TextWrapped("Starting RL Practice Hub in the background...");
                ImGui::TextDisabled("If this takes more than a few seconds, open RL Practice Hub from the Start menu.");
            } else {
                ImGui::TextWrapped("Loading your career...");
            }
        } else if (!(*st)["exists"].truthy()) {
            NewCareer(*st, busy);
        } else {
            Career(*st, busy);
        }
        ImGui::End();
        PopStyle();
    }

private:
    std::filesystem::path run_;
    std::thread worker_;
    std::mutex m_;
    std::condition_variable cv_;
    bool stop_ = false, offline_ = false, inFlight_ = false;
    std::shared_ptr<const Json> state_;
    std::deque<std::pair<std::string, std::string>> queue_;   // (action, json body)
    std::string banner_;
    bool bannerErr_ = false;
    std::string seenResult_;
    std::chrono::steady_clock::time_point lastLaunch_{};
    float scale_ = 1.25f;
    // new career form
    char name_[32] = "", team_[32] = "";
    int region_ = 0, rank_ = 15;
    bool confirmDelete_ = false;

    // -------------------------------------------------------------------------------------- network

    static bool Http(const wchar_t* method, const std::wstring& path, const std::string& body, std::string& out) {
        bool ok = false;
        HINTERNET s = WinHttpOpen(L"RLPracticeHubCareer/1.0", WINHTTP_ACCESS_TYPE_NO_PROXY, WINHTTP_NO_PROXY_NAME, WINHTTP_NO_PROXY_BYPASS, 0);
        if (!s) return false;
        WinHttpSetTimeouts(s, 1500, 1500, 5000, 120000);   // Play waits for the map to load
        HINTERNET c = WinHttpConnect(s, L"127.0.0.1", 47561, 0);
        HINTERNET r = c ? WinHttpOpenRequest(c, method, path.c_str(), nullptr, WINHTTP_NO_REFERER, WINHTTP_DEFAULT_ACCEPT_TYPES, 0) : nullptr;
        if (r) {
            const wchar_t* hdr = L"Content-Type: application/json\r\n";
            if (WinHttpSendRequest(r, hdr, (DWORD)-1L, (LPVOID)(body.empty() ? nullptr : body.data()), (DWORD)body.size(), (DWORD)body.size(), 0) &&
                WinHttpReceiveResponse(r, nullptr)) {
                DWORD avail = 0;
                out.clear();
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

    void LaunchApp() {
        auto now = std::chrono::steady_clock::now();
        if (now - lastLaunch_ < std::chrono::seconds(20)) return;
        lastLaunch_ = now;
        std::ifstream f(run_ / "hub-command.txt");
        std::string cmd((std::istreambuf_iterator<char>(f)), std::istreambuf_iterator<char>());
        if (cmd.empty()) return;
        cmd += " --no-window";
        int n = MultiByteToWideChar(CP_UTF8, 0, cmd.c_str(), -1, nullptr, 0);
        std::wstring w(n, L'\0');
        MultiByteToWideChar(CP_UTF8, 0, cmd.c_str(), -1, w.data(), n);
        STARTUPINFOW si{sizeof(si)};
        PROCESS_INFORMATION pi{};
        if (CreateProcessW(nullptr, w.data(), nullptr, nullptr, FALSE, CREATE_NO_WINDOW | DETACHED_PROCESS, nullptr, nullptr, &si, &pi)) {
            CloseHandle(pi.hThread);
            CloseHandle(pi.hProcess);
        }
    }

    bool GameActive() {
        auto st = state_;
        if (!st) return false;
        std::string g = (*st)["game"]["state"].str();
        return g == "loading" || g == "playing";
    }

    void Loop() {
        while (true) {
            std::pair<std::string, std::string> job;
            bool haveJob = false;
            {
                std::unique_lock<std::mutex> l(m_);
                auto wait = (open || GameActive()) ? std::chrono::milliseconds(1000) : std::chrono::milliseconds(4000);
                cv_.wait_for(l, wait, [this] { return stop_ || !queue_.empty(); });
                if (stop_) return;
                if (!queue_.empty()) {
                    job = queue_.front();
                    queue_.pop_front();
                    haveJob = inFlight_ = true;
                }
            }
            if (haveJob) {
                std::string out;
                std::wstring path = L"/api/career/" + std::wstring(job.first.begin(), job.first.end());
                bool ok = Http(L"POST", path, job.second, out);
                Json r = Json::parse(out);
                std::lock_guard<std::mutex> l(m_);
                inFlight_ = false;
                if (!ok) { banner_ = "RL Practice Hub isn't responding."; bannerErr_ = true; }
                else if (!r["ok"].truthy()) { banner_ = r["error"].str().empty() ? "Something went wrong." : r["error"].str(); bannerErr_ = true; }
                else {
                    banner_ = r["message"].str();
                    bannerErr_ = false;
                    if (job.first == "play") wantToggle = open.load();   // close the menu: time to play
                }
            }
            if (!open && !GameActive() && !haveJob) {
                // closed: a light check so the menu can pop up with the result after a game
                std::lock_guard<std::mutex> l(m_);
                if (!state_) continue;
            }
            std::string out;
            if (Http(L"GET", L"/api/career", "", out)) {
                auto j = std::make_shared<Json>(Json::parse(out));
                std::lock_guard<std::mutex> l(m_);
                bool wasActive = GameActive();
                state_ = j;
                offline_ = false;
                // a game just finished while the menu was closed: show the result
                std::string fin = (*j)["game"]["state"].str();
                std::string key = (*j)["game"]["result"].ok() ? (*j)["series"]["id"].str() + ":" + (*j)["player"]["games"].str() : "";
                if (fin == "finished" && !key.empty() && key != seenResult_) {
                    seenResult_ = key;
                    if (!open && wasActive) wantToggle = true;
                }
            } else {
                std::lock_guard<std::mutex> l(m_);
                offline_ = true;
                if (open) LaunchApp();
            }
        }
    }

    void Post(const std::string& action, const std::string& body = "{}") {
        {
            std::lock_guard<std::mutex> l(m_);
            queue_.emplace_back(action, body);
            banner_.clear();
        }
        cv_.notify_all();
    }

    // -------------------------------------------------------------------------------------- look

    static ImVec4 Accent() { return ImVec4(0.30f, 0.62f, 1.00f, 1.f); }
    static ImVec4 Orange() { return ImVec4(1.00f, 0.60f, 0.20f, 1.f); }
    static ImVec4 Green() { return ImVec4(0.40f, 0.85f, 0.45f, 1.f); }
    static ImVec4 Red() { return ImVec4(1.00f, 0.42f, 0.42f, 1.f); }
    static ImVec4 Dim() { return ImVec4(0.62f, 0.66f, 0.74f, 1.f); }

    void PushStyle() {
        ImGui::PushStyleColor(ImGuiCol_WindowBg, ImVec4(0.06f, 0.07f, 0.10f, 0.97f));
        ImGui::PushStyleColor(ImGuiCol_TitleBgActive, ImVec4(0.09f, 0.20f, 0.40f, 1.f));
        ImGui::PushStyleColor(ImGuiCol_TitleBg, ImVec4(0.09f, 0.14f, 0.26f, 1.f));
        ImGui::PushStyleColor(ImGuiCol_Button, ImVec4(0.16f, 0.40f, 0.80f, 1.f));
        ImGui::PushStyleColor(ImGuiCol_ButtonHovered, ImVec4(0.22f, 0.50f, 0.95f, 1.f));
        ImGui::PushStyleColor(ImGuiCol_ButtonActive, ImVec4(0.12f, 0.32f, 0.68f, 1.f));
        ImGui::PushStyleColor(ImGuiCol_Tab, ImVec4(0.12f, 0.16f, 0.24f, 1.f));
        ImGui::PushStyleColor(ImGuiCol_TabHovered, ImVec4(0.22f, 0.45f, 0.85f, 1.f));
        ImGui::PushStyleColor(ImGuiCol_TabActive, ImVec4(0.16f, 0.36f, 0.72f, 1.f));
        ImGui::PushStyleColor(ImGuiCol_ChildBg, ImVec4(0.10f, 0.12f, 0.17f, 1.f));
        ImGui::PushStyleVar(ImGuiStyleVar_WindowPadding, ImVec2(18, 14));
        ImGui::PushStyleVar(ImGuiStyleVar_FramePadding, ImVec2(12, 7));
        ImGui::PushStyleVar(ImGuiStyleVar_ItemSpacing, ImVec2(10, 8));
        ImGui::PushStyleVar(ImGuiStyleVar_FrameRounding, 5.f);
        ImGui::PushStyleVar(ImGuiStyleVar_ChildRounding, 6.f);
    }
    void PopStyle() {
        ImGui::PopStyleVar(5);
        ImGui::PopStyleColor(10);
    }

    static void Title(const char* t) {
        ImGui::PushStyleColor(ImGuiCol_Text, Accent());
        ImGui::TextUnformatted(t);
        ImGui::PopStyleColor();
    }
    static bool BigButton(const char* label, bool enabled = true, float w = 0) {
        if (!enabled) ImGui::PushStyleVar(ImGuiStyleVar_Alpha, 0.45f);
        bool clicked = ImGui::Button(label, ImVec2(w, 0)) && enabled;
        if (!enabled) ImGui::PopStyleVar();
        return clicked;
    }

    // -------------------------------------------------------------------------------------- screens

    void NewCareer(const Json& st, bool busy) {
        Title("START YOUR CAREER");
        ImGui::TextWrapped("Start as an unknown in the real RLCS scene. Play your series in your own game against bots named and tuned after the real pros; the rest of the world is simulated and keeps moving with real roster changes.");
        ImGui::Spacing();
        ImGui::PushItemWidth(380);
        ImGui::InputText("Your player name", name_, sizeof name_);
        ImGui::InputText("Your team name", team_, sizeof team_);
        const Json& regions = st["regions"];
        std::vector<std::string> codes, labels;
        for (auto& kv : regions.o) { codes.push_back(kv.first); labels.push_back(kv.second.str()); }
        if (region_ >= (int)codes.size()) region_ = 0;
        if (ImGui::BeginCombo("Region", labels.empty() ? "" : labels[region_].c_str())) {
            for (int i = 0; i < (int)labels.size(); i++)
                if (ImGui::Selectable(labels[i].c_str(), i == region_)) region_ = i;
            ImGui::EndCombo();
        }
        const Json& rk = st["ranks"];
        std::string cur;
        for (size_t i = 0; i < rk.size(); i++) if (rk[i]["index"].num() == rank_) cur = rk[i]["name"].str();
        if (ImGui::BeginCombo("Your rank (sets your starting level)", cur.c_str())) {
            for (size_t i = 0; i < rk.size(); i++)
                if (ImGui::Selectable(rk[i]["name"].str().c_str(), rk[i]["index"].num() == rank_)) rank_ = rk[i]["index"].num();
            ImGui::EndCombo();
        }
        ImGui::PopItemWidth();
        ImGui::Spacing();
        if (BigButton("  Start career  ", !busy && name_[0] && !codes.empty())) {
            Post("new", "{\"name\":" + jstr(name_) + ",\"team\":" + jstr(team_) + ",\"region\":" + jstr(codes[region_]) +
                            ",\"rank\":" + std::to_string(rank_) + "}");
        }
        ImGui::Spacing();
        ImGui::TextDisabled("%s", st["source"].str().c_str());
    }

    void Career(const Json& st, bool busy) {
        const Json& p = st["player"];
        const Json& team = st["team"];
        const Json& ev = st["event"];
        // header
        ImGui::PushStyleColor(ImGuiCol_Text, ImVec4(1, 1, 1, 1));
        ImGui::SetWindowFontScale(scale_ * 1.35f);
        ImGui::Text("%s", p["name"].str().c_str());
        ImGui::SetWindowFontScale(scale_);
        ImGui::PopStyleColor();
        ImGui::SameLine();
        ImGui::TextColored(Dim(), "  %s  |  %s  |  rating %d (%s)  |  %s", team["name"].str().c_str(), p["region_name"].str().c_str(),
                           p["rating"].num(), p["rank"].str().c_str(), st["season"]["label"].str().c_str());
        ImGui::TextColored(Accent(), "%s", ev["name"].str().c_str());
        if (!ev["location"].str().empty()) { ImGui::SameLine(); ImGui::TextColored(Dim(), " - %s", ev["location"].str().c_str()); }
        ImGui::Separator();
        if (ImGui::BeginTabBar("career")) {
            if (ImGui::BeginTabItem("Home")) { Home(st, busy); ImGui::EndTabItem(); }
            if (ImGui::BeginTabItem("Event")) { Event(st); ImGui::EndTabItem(); }
            if (ImGui::BeginTabItem("Standings")) { Standings(st); ImGui::EndTabItem(); }
            std::string offersLabel = st["offers"].size() ? "Team & offers (" + std::to_string(st["offers"].size()) + ")###team" : "Team & offers###team";
            if (ImGui::BeginTabItem(offersLabel.c_str())) { Team(st, busy); ImGui::EndTabItem(); }
            if (ImGui::BeginTabItem("Season")) { Season(st); ImGui::EndTabItem(); }
            if (ImGui::BeginTabItem("News")) { News(st, 200); ImGui::EndTabItem(); }
            if (ImGui::BeginTabItem("Profile")) { Profile(st, busy); ImGui::EndTabItem(); }
            ImGui::EndTabBar();
        }
    }

    static void RosterTable(const Json& t) {
        for (size_t i = 0; i < t["players"].size(); i++) {
            const Json& pl = t["players"][i];
            bool you = pl["you"].truthy();
            ImGui::TextColored(you ? Green() : ImVec4(1, 1, 1, 1), "  %s", pl["name"].str().c_str());
            ImGui::SameLine(240);
            ImGui::TextColored(Dim(), "%s  %d", you ? "you" : pl["rank"].str().c_str(), pl["rating"].num());
        }
    }

    static std::string GamesText(const Json& games, bool mineFirst) {
        std::string s;
        for (size_t i = 0; i < games.size(); i++) {
            int a = games[i][0].num(), b = games[i][1].num();
            if (!mineFirst) std::swap(a, b);
            s += (i ? "   " : "") + std::to_string(a) + "-" + std::to_string(b) + (games[i][2].truthy() ? " OT" : "");
        }
        return s;
    }

    void Home(const Json& st, bool busy) {
        float w = ImGui::GetContentRegionAvail().x;
        ImGui::BeginChild("next", ImVec2(w * 0.62f, 0), true);
        const Json& s = st["series"];
        const Json& g = st["game"];
        std::string gs = g["state"].str();
        Title("NEXT UP");
        if (s.ok()) {
            const Json& opp = s["opponent"];
            ImGui::Text("%s  -  best of %d", s["label"].str().c_str(), s["bo"].num());
            ImGui::SetWindowFontScale(scale_ * 1.5f);
            ImGui::TextColored(Green(), "%s", st["team"]["name"].str().c_str());
            ImGui::SameLine();
            ImGui::Text("  %d - %d  ", s["wins"].num(), s["losses"].num());
            ImGui::SameLine();
            ImGui::TextColored(Orange(), "%s", opp["name"].str().c_str());
            ImGui::SetWindowFontScale(scale_);
            if (s["games"].size()) ImGui::TextColored(Dim(), "Games: %s", GamesText(s["games"], true).c_str());
            ImGui::Spacing();
            ImGui::Columns(2, nullptr, false);
            ImGui::TextColored(Green(), "Your team (%d)", st["team"]["rating"].num());
            RosterTable(st["team"]);
            ImGui::NextColumn();
            ImGui::TextColored(Orange(), "%s (%d)", opp["name"].str().c_str(), opp["rating"].num());
            RosterTable(opp);
            ImGui::Columns(1);
            ImGui::Spacing();
            ImGui::Separator();
            if (gs == "loading") {
                ImGui::TextColored(Accent(), "Loading the map...");
            } else if (gs == "playing") {
                const Json& live = g["live"];
                ImGui::TextColored(Accent(), "Game %d on %s in progress", g["game_no"].num(), g["map"].str().c_str());
                if (live.ok()) ImGui::Text("Score %d - %d", live["score"][0].num(), live["score"][1].num());
                ImGui::TextDisabled("Close this menu (Esc or the X) and play. It reopens when the game ends.");
                if (BigButton("Abandon this game", !busy)) Post("stop_game");
            } else {
                if (gs == "finished" && g["result"].ok()) {
                    bool won = g["result"]["won"].truthy();
                    ImGui::TextColored(won ? Green() : Red(), won ? "You won game %d %d-%d!" : "You lost game %d %d-%d.",
                                       g["game_no"].num(), g["score"][0].num(), g["score"][1].num());
                }
                std::string play = "  Play game " + std::to_string(s["game_no"].num()) + "  ";
                if (BigButton(play.c_str(), !busy && st["rl"].str() == "rlbot")) Post("play");
                ImGui::SameLine();
                if (BigButton("Simulate series", !busy)) Post("sim");
                if (st["rl"].str() != "rlbot")
                    ImGui::TextColored(Red(), "Start Rocket League from RL Practice Hub (Play page) so bots can join.");
                else
                    ImGui::TextDisabled("Play hosts the next map of the event's pool and spawns both teams.");
            }
        } else {
            const Json& ev = st["event"];
            if (ev["in_event"].truthy())
                ImGui::TextWrapped("Waiting for the other matches of this round.");
            else
                ImGui::TextWrapped("You're not in %s. Simulate it and see who wins.", ev["name"].str().c_str());
            ImGui::Spacing();
            if (BigButton("  Continue  ", !busy)) Post("advance");
        }
        ImGui::EndChild();
        ImGui::SameLine();
        ImGui::BeginChild("feed", ImVec2(0, 0), true);
        Title("NEWS");
        News(st, 14);
        ImGui::EndChild();
    }

    void Event(const Json& st) {
        const Json& ev = st["event"];
        ImGui::Text("%s  -  stage: %s, round %d", ev["name"].str().c_str(), ev["stage"].str().c_str(), ev["round"].num());
        std::string pool;
        for (size_t i = 0; i < ev["maps"].size(); i++) pool += (i ? ", " : "") + ev["maps"][i].str();
        ImGui::TextColored(Dim(), "Map pool: %s", pool.c_str());
        ImGui::Columns(2, nullptr, true);
        Title("SWISS RECORDS");
        for (size_t i = 0; i < ev["records"].size(); i++) {
            const Json& r = ev["records"][i];
            ImGui::TextColored(r["you"].truthy() ? Green() : ImVec4(1, 1, 1, 1), "%d-%d  %s", r["w"].num(), r["l"].num(), r["team"].str().c_str());
        }
        ImGui::NextColumn();
        Title("MATCHES");
        const Json& ms = ev["matches"];
        for (size_t k = ms.size(); k-- > 0;) {
            const Json& m = ms[k];
            int a = 0, b = 0;
            for (size_t i = 0; i < m["games"].size(); i++) (m["games"][i][0].num() > m["games"][i][1].num() ? a : b)++;
            ImVec4 col = m["you"].truthy() ? Green() : ImVec4(1, 1, 1, 1);
            if (m["winner"].ok())
                ImGui::TextColored(col, "%s  %d-%d  %s", m["t1"].str().c_str(), a, b, m["t2"].str().c_str());
            else
                ImGui::TextColored(col, "%s  vs  %s", m["t1"].str().c_str(), m["t2"].str().c_str());
            ImGui::SameLine();
            ImGui::TextColored(Dim(), " %s", m["label"].str().c_str());
        }
        ImGui::Columns(1);
    }

    void Standings(const Json& st) {
        Title("SEASON POINTS");
        ImGui::TextColored(Dim(), "Top teams by region qualify for the Majors and Worlds.");
        const Json& t = st["standings"];
        for (size_t i = 0; i < t.size(); i++) {
            const Json& r = t[i];
            ImGui::TextColored(r["you"].truthy() ? Green() : ImVec4(1, 1, 1, 1), "%2d.  %s", (int)i + 1, r["team"].str().c_str());
            ImGui::SameLine(420);
            ImGui::Text("%d pts", r["points"].num());
            ImGui::SameLine(540);
            ImGui::TextColored(Dim(), "rating %d", r["rating"].num());
        }
    }

    void Team(const Json& st, bool busy) {
        Title("YOUR TEAM");
        ImGui::Text("%s  (rating %d)", st["team"]["name"].str().c_str(), st["team"]["rating"].num());
        RosterTable(st["team"]);
        ImGui::Spacing();
        Title("OFFERS");
        const Json& o = st["offers"];
        if (!o.size()) ImGui::TextColored(Dim(), "No offers right now. Win series and raise your rating to get noticed.");
        for (size_t i = 0; i < o.size(); i++) {
            const Json& of = o[i];
            ImGui::PushID((int)i);
            std::string mates;
            for (size_t k = 0; k < of["mates"].size(); k++) mates += (k ? ", " : "") + of["mates"][k].str();
            ImGui::Text("%s (rating %d) want you to replace %s. You'd play with %s.", of["team"].str().c_str(), of["rating"].num(),
                        of["replaces_name"].str().c_str(), mates.c_str());
            if (BigButton("Sign", !busy)) Post("offer", "{\"team\":" + jstr(of["team"].str()) + ",\"accept\":true}");
            ImGui::SameLine();
            if (BigButton("Decline", !busy)) Post("offer", "{\"team\":" + jstr(of["team"].str()) + ",\"accept\":false}");
            ImGui::PopID();
            ImGui::Separator();
        }
    }

    void Season(const Json& st) {
        Title(st["season"]["label"].str().c_str());
        const Json& sch = st["season"]["schedule"];
        for (size_t i = 0; i < sch.size(); i++) {
            const Json& e = sch[i];
            std::string state = e["state"].str();
            ImVec4 col = state == "live" ? Accent() : (state == "done" ? Dim() : ImVec4(1, 1, 1, 1));
            ImGui::TextColored(col, "%s  %s", state == "done" ? "done " : (state == "live" ? "now  " : "     "), e["name"].str().c_str());
        }
        ImGui::Spacing();
        Title("YOUR RESULTS");
        const Json& h = st["history"];
        if (!h.size()) ImGui::TextColored(Dim(), "Nothing yet.");
        for (size_t k = h.size(); k-- > 0;)
            ImGui::Text("%s  %s  -  %s (%s)", h[k]["season"].str().c_str(), h[k]["event"].str().c_str(), h[k]["place"].str().c_str(), h[k]["team"].str().c_str());
    }

    void News(const Json& st, size_t maxItems) {
        const Json& n = st["news"];
        for (size_t i = 0; i < n.size() && i < maxItems; i++) {
            ImGui::TextColored(Dim(), "Day %d", n[i]["at"].num());
            ImGui::SameLine();
            ImGui::TextWrapped("%s", n[i]["text"].str().c_str());
        }
    }

    void Profile(const Json& st, bool busy) {
        const Json& p = st["player"];
        const Json& s = p["stats"];
        Title("CAREER");
        ImGui::Text("Games played %d, won %d. Series won %d, lost %d.", p["games"].num(), p["wins"].num(), p["series_won"].num(), p["series_lost"].num());
        ImGui::Text("Goals %d   Assists %d   Saves %d   Shots %d   Demos %d", s["goals"].num(), s["assists"].num(), s["saves"].num(), s["shots"].num(), s["demos"].num());
        const Json& t = p["titles"];
        if (t.size()) {
            Title("TITLES");
            for (size_t i = 0; i < t.size(); i++) ImGui::BulletText("%s", t[i].str().c_str());
        }
        ImGui::Spacing();
        ImGui::SliderFloat("Text size", &scale_, 0.9f, 2.0f, "%.2f");
        ImGui::Spacing();
        if (!confirmDelete_) {
            if (BigButton("Delete this career...", !busy)) confirmDelete_ = true;
        } else {
            ImGui::TextColored(Red(), "Delete your career for good? This can't be undone.");
            if (BigButton("Yes, delete it", !busy)) { Post("delete"); confirmDelete_ = false; }
            ImGui::SameLine();
            if (BigButton("Keep it")) confirmDelete_ = false;
        }
        ImGui::Spacing();
        ImGui::TextDisabled("Pro data: %s", st["source"].str().c_str());
    }
};
