// Small JSON reader for the career menu (the app's API answers are a few KB).
#pragma once
#include <cstdlib>
#include <string>
#include <utility>
#include <vector>

struct Json {
    enum Type { Null, Bool, Num, Str, Arr, Obj } t = Null;
    bool b = false;
    double n = 0;
    std::string s;
    std::vector<Json> a;
    std::vector<std::pair<std::string, Json>> o;

    static const Json& none() { static Json j; return j; }
    const Json& operator[](const char* k) const {
        if (t == Obj) for (auto& kv : o) if (kv.first == k) return kv.second;
        return none();
    }
    const Json& operator[](size_t i) const { return (t == Arr && i < a.size()) ? a[i] : none(); }
    const Json& operator[](int i) const { return i < 0 ? none() : (*this)[(size_t)i]; }
    size_t size() const { return t == Arr ? a.size() : (t == Obj ? o.size() : 0); }
    bool ok() const { return t != Null; }
    bool truthy() const { return t == Bool ? b : (t == Num ? n != 0 : (t == Str ? !s.empty() : t != Null)); }
    int num() const { return t == Num ? (int)n : (t == Str ? std::atoi(s.c_str()) : 0); }
    std::string str() const {
        if (t == Str) return s;
        if (t == Num) { char buf[32]; snprintf(buf, sizeof buf, "%g", n); return buf; }
        if (t == Bool) return b ? "true" : "false";
        return "";
    }

    static Json parse(const std::string& text) {
        size_t i = 0;
        Json j;
        try { j = value(text, i); } catch (...) { j = Json(); }
        return j;
    }

private:
    static void ws(const std::string& s, size_t& i) { while (i < s.size() && (s[i] == ' ' || s[i] == '\n' || s[i] == '\r' || s[i] == '\t')) i++; }
    static void utf8(std::string& out, unsigned cp) {
        if (cp < 0x80) out += (char)cp;
        else if (cp < 0x800) { out += (char)(0xC0 | (cp >> 6)); out += (char)(0x80 | (cp & 0x3F)); }
        else if (cp < 0x10000) { out += (char)(0xE0 | (cp >> 12)); out += (char)(0x80 | ((cp >> 6) & 0x3F)); out += (char)(0x80 | (cp & 0x3F)); }
        else { out += (char)(0xF0 | (cp >> 18)); out += (char)(0x80 | ((cp >> 12) & 0x3F)); out += (char)(0x80 | ((cp >> 6) & 0x3F)); out += (char)(0x80 | (cp & 0x3F)); }
    }
    static std::string string(const std::string& s, size_t& i) {
        std::string out;
        i++;  // opening quote
        while (i < s.size() && s[i] != '"') {
            char c = s[i++];
            if (c != '\\') { out += c; continue; }
            char e = s.at(i++);
            switch (e) {
            case 'n': out += '\n'; break;
            case 't': out += '\t'; break;
            case 'r': out += '\r'; break;
            case 'b': out += '\b'; break;
            case 'f': out += '\f'; break;
            case 'u': {
                unsigned cp = std::strtoul(s.substr(i, 4).c_str(), nullptr, 16);
                i += 4;
                if (cp >= 0xD800 && cp < 0xDC00 && i + 6 <= s.size() && s[i] == '\\' && s[i + 1] == 'u') {
                    unsigned lo = std::strtoul(s.substr(i + 2, 4).c_str(), nullptr, 16);
                    cp = 0x10000 + ((cp - 0xD800) << 10) + (lo - 0xDC00);
                    i += 6;
                }
                utf8(out, cp);
                break;
            }
            default: out += e;
            }
        }
        i++;  // closing quote
        return out;
    }
    static Json value(const std::string& s, size_t& i) {
        ws(s, i);
        Json j;
        if (i >= s.size()) throw 0;
        char c = s[i];
        if (c == '{') {
            j.t = Obj; i++; ws(s, i);
            if (s.at(i) == '}') { i++; return j; }
            while (true) {
                ws(s, i);
                std::string k = string(s, i);
                ws(s, i);
                if (s.at(i++) != ':') throw 0;
                j.o.emplace_back(k, value(s, i));
                ws(s, i);
                char d = s.at(i++);
                if (d == '}') break;
                if (d != ',') throw 0;
            }
        } else if (c == '[') {
            j.t = Arr; i++; ws(s, i);
            if (s.at(i) == ']') { i++; return j; }
            while (true) {
                j.a.push_back(value(s, i));
                ws(s, i);
                char d = s.at(i++);
                if (d == ']') break;
                if (d != ',') throw 0;
            }
        } else if (c == '"') {
            j.t = Str; j.s = string(s, i);
        } else if (s.compare(i, 4, "true") == 0) { j.t = Bool; j.b = true; i += 4; }
        else if (s.compare(i, 5, "false") == 0) { j.t = Bool; i += 5; }
        else if (s.compare(i, 4, "null") == 0) { i += 4; }
        else {
            char* end = nullptr;
            j.t = Num; j.n = std::strtod(s.c_str() + i, &end);
            if (end == s.c_str() + i) throw 0;
            i = end - s.c_str();
        }
        return j;
    }
};

// JSON string literal for request bodies
inline std::string jstr(const std::string& v) {
    std::string out = "\"";
    for (unsigned char c : v) {
        if (c == '"' || c == '\\') { out += '\\'; out += (char)c; }
        else if (c < 0x20) { char buf[8]; snprintf(buf, sizeof buf, "\\u%04x", c); out += buf; }
        else out += (char)c;
    }
    return out + "\"";
}
