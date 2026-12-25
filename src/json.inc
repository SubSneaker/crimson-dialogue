// A small JSON reader: enough for the files the web tool writes. Included by cdbanter.cpp.
// Text stays UTF-8. Anything malformed makes the whole read fail; nothing is guessed.

struct JVal
{
    enum Type { TNull, TBool, TNum, TStr, TArr, TObj };
    Type type = TNull;
    bool b = false;
    double n = 0;
    std::string s;
    std::vector<JVal> a;
    std::vector<std::pair<std::string, JVal>> o;

    const JVal* Get(const char* key) const
    {
        if (type != TObj) return nullptr;
        for (const auto& kv : o)
            if (kv.first == key) return &kv.second;
        return nullptr;
    }
    std::string Str(const char* key, const char* def = "") const
    {
        const JVal* v = Get(key);
        return v && v->type == TStr ? v->s : std::string(def);
    }
    long long Int(const char* key, long long def = 0) const
    {
        const JVal* v = Get(key);
        return v && v->type == TNum ? (long long)v->n : def;
    }
    bool Flag(const char* key, bool def) const
    {
        const JVal* v = Get(key);
        return v && v->type == TBool ? v->b : def;
    }
    const std::vector<JVal>& List(const char* key) const
    {
        static const std::vector<JVal> none;
        const JVal* v = Get(key);
        return v && v->type == TArr ? v->a : none;
    }
};

struct JReader
{
    const char* p;
    const char* e;
    int depth = 0;

    void Ws()
    {
        while (p < e && (*p == ' ' || *p == '\t' || *p == '\r' || *p == '\n')) ++p;
    }

    static void PutUtf8(std::string& out, unsigned cp)
    {
        if (cp < 0x80) out += (char)cp;
        else if (cp < 0x800)
        {
            out += (char)(0xC0 | (cp >> 6));
            out += (char)(0x80 | (cp & 0x3F));
        }
        else if (cp < 0x10000)
        {
            out += (char)(0xE0 | (cp >> 12));
            out += (char)(0x80 | ((cp >> 6) & 0x3F));
            out += (char)(0x80 | (cp & 0x3F));
        }
        else
        {
            out += (char)(0xF0 | (cp >> 18));
            out += (char)(0x80 | ((cp >> 12) & 0x3F));
            out += (char)(0x80 | ((cp >> 6) & 0x3F));
            out += (char)(0x80 | (cp & 0x3F));
        }
    }

    bool Hex4(unsigned* out)
    {
        if (e - p < 4) return false;
        unsigned v = 0;
        for (int i = 0; i < 4; ++i)
        {
            const char c = p[i];
            v <<= 4;
            if (c >= '0' && c <= '9') v |= c - '0';
            else if (c >= 'a' && c <= 'f') v |= c - 'a' + 10;
            else if (c >= 'A' && c <= 'F') v |= c - 'A' + 10;
            else return false;
        }
        p += 4;
        *out = v;
        return true;
    }

    bool String(std::string& out)
    {
        if (p >= e || *p != '"') return false;
        ++p;
        out.clear();
        while (p < e && *p != '"')
        {
            if (*p != '\\')
            {
                out += *p++;
                continue;
            }
            if (++p >= e) return false;
            const char c = *p++;
            switch (c)
            {
            case '"': out += '"'; break;
            case '\\': out += '\\'; break;
            case '/': out += '/'; break;
            case 'b': out += '\b'; break;
            case 'f': out += '\f'; break;
            case 'n': out += '\n'; break;
            case 'r': out += '\r'; break;
            case 't': out += '\t'; break;
            case 'u':
            {
                unsigned cp = 0;
                if (!Hex4(&cp)) return false;
                if (cp >= 0xD800 && cp < 0xDC00)   // first half of a pair
                {
                    unsigned lo = 0;
                    if (e - p < 6 || p[0] != '\\' || p[1] != 'u') return false;
                    p += 2;
                    if (!Hex4(&lo) || lo < 0xDC00 || lo > 0xDFFF) return false;
                    cp = 0x10000 + ((cp - 0xD800) << 10) + (lo - 0xDC00);
                }
                else if (cp >= 0xDC00 && cp < 0xE000) return false;
                PutUtf8(out, cp);
                break;
            }
            default: return false;
            }
        }
        if (p >= e) return false;
        ++p;
        return true;
    }

    bool Value(JVal& v)
    {
        Ws();
        if (p >= e || ++depth > 40) return false;
        bool ok = false;
        const char c = *p;
        if (c == '{')
        {
            ++p;
            v.type = JVal::TObj;
            Ws();
            if (p < e && *p == '}')
            {
                ++p;
                ok = true;
            }
            else
                for (;;)
                {
                    Ws();
                    std::string key;
                    if (!String(key)) break;
                    Ws();
                    if (p >= e || *p != ':') break;
                    ++p;
                    v.o.emplace_back(std::move(key), JVal());
                    if (!Value(v.o.back().second)) break;
                    Ws();
                    if (p < e && *p == ',')
                    {
                        ++p;
                        continue;
                    }
                    if (p < e && *p == '}')
                    {
                        ++p;
                        ok = true;
                    }
                    break;
                }
        }
        else if (c == '[')
        {
            ++p;
            v.type = JVal::TArr;
            Ws();
            if (p < e && *p == ']')
            {
                ++p;
                ok = true;
            }
            else
                for (;;)
                {
                    v.a.emplace_back();
                    if (!Value(v.a.back())) break;
                    Ws();
                    if (p < e && *p == ',')
                    {
                        ++p;
                        continue;
                    }
                    if (p < e && *p == ']')
                    {
                        ++p;
                        ok = true;
                    }
                    break;
                }
        }
        else if (c == '"')
        {
            v.type = JVal::TStr;
            ok = String(v.s);
        }
        else if (c == 't' && e - p >= 4 && !memcmp(p, "true", 4))
        {
            v.type = JVal::TBool;
            v.b = true;
            p += 4;
            ok = true;
        }
        else if (c == 'f' && e - p >= 5 && !memcmp(p, "false", 5))
        {
            v.type = JVal::TBool;
            v.b = false;
            p += 5;
            ok = true;
        }
        else if (c == 'n' && e - p >= 4 && !memcmp(p, "null", 4))
        {
            v.type = JVal::TNull;
            p += 4;
            ok = true;
        }
        else if (c == '-' || (c >= '0' && c <= '9'))
        {
            char buf[40];
            size_t n = 0;
            while (p < e && n < sizeof(buf) - 1 && ((*p >= '0' && *p <= '9') || *p == '-' || *p == '+' || *p == '.' || *p == 'e' || *p == 'E'))
                buf[n++] = *p++;
            buf[n] = 0;
            char* end = nullptr;
            v.n = strtod(buf, &end);
            v.type = JVal::TNum;
            ok = end && *end == 0 && n > 0;
        }
        --depth;
        return ok;
    }
};

static bool JsonParse(const std::string& text, JVal& out)
{
    JReader r;
    r.p = text.data();
    r.e = r.p + text.size();
    if (text.size() >= 3 && !memcmp(r.p, "\xEF\xBB\xBF", 3)) r.p += 3;
    out = JVal();
    if (!r.Value(out)) return false;
    r.Ws();
    return r.p == r.e;
}

static std::string JsonQuote(const std::string& s)
{
    std::string o = "\"";
    for (unsigned char c : s)
    {
        if (c == '"' || c == '\\')
        {
            o += '\\';
            o += (char)c;
        }
        else if (c == '\n') o += "\\n";
        else if (c == '\r') o += "\\r";
        else if (c == '\t') o += "\\t";
        else if (c < 32) o += ' ';
        else o += (char)c;
    }
    return o + "\"";
}
