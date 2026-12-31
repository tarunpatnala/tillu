import Foundation

/// One thing for the phone to do. Everything that Tillu understands ends up as these, so nothing else can happen.
public enum Act: Equatable, Codable {
    case timer(seconds: Int, name: String? = nil)
    case timeLeft
    case cancelTimer
    case alarm(When)
    case cancelAlarms
    case reminder(text: String, when: When?)
    case event(title: String, when: When, minutes: Int = 60)
    /// What is in the calendar on this day.
    case agenda(Date)
    case reminders
    case note(String)
    case open(Place)
    case search(Place, query: String)
    case web(URL)
    case directions(to: String, how: Travel)
    case call(String, video: Bool)
    case message(to: String, text: String, app: Place?)
    case mail(to: String, text: String)
    case torch(Bool)
    case brightness(Level)
    case music(Music)
    case battery
    case shortcut(String)

    public enum Travel: String, Codable { case car = "d", walk = "w", transit = "r" }
    public enum Level: Equatable, Codable { case up, down, to(Int) }
    public enum Music: String, Codable { case play, pause, next, previous }

    /// Does it leave Tillu for another app? Then nothing can follow it, because iOS stops Tillu in the background.
    public var leaves: Bool {
        switch self {
        case .open, .search, .web, .directions, .call, .shortcut: true
        case .message(_, _, let app): app != nil
        default: false
        }
    }
}

/// An app or a site, and how to get into it.
public struct Place: Equatable, Codable {
    public let name: String
    /// Opens the app. Nil for a site without one.
    public let app: String?
    /// Opens a search in the app, with {} for the words.
    public let appSearch: String?
    /// The same on the web, for when the app is not installed. nil when there is no such page.
    public let site: String?
    public let siteSearch: String?

    init(_ name: String, app: String? = nil, search: String? = nil, site: String? = nil, siteSearch: String? = nil) {
        (self.name, self.app, self.appSearch, self.site, self.siteSearch) = (name, app, search, site, siteSearch)
    }

    /// An app that the user added, with a link that opens it.
    public init(name: String, link: String) { self.init(name, app: link) }

    /// The links to try, best first.
    public func links(query: String? = nil) -> [URL] {
        guard let query else { return [app, site].compactMap { $0.flatMap(URL.init(string:)) } }
        var allowed = CharacterSet.alphanumerics
        allowed.insert(charactersIn: "-._~")
        let words = query.addingPercentEncoding(withAllowedCharacters: allowed) ?? ""
        return [appSearch, siteSearch].compactMap { $0.flatMap { URL(string: $0.replacingOccurrences(of: "{}", with: words)) } }
    }
}

public enum Places {
    /// Apple's own apps first. The links are not promised by their makers, so each has to be tried on a phone.
    public static let all: [Place] = [
        Place("App Store", app: "itms-apps://", search: "itms-apps://search.itunes.apple.com/WebObjects/MZSearch.woa/wa/search?media=software&term={}"),
        Place("Books", app: "ibooks://"),
        Place("Calendar", app: "calshow://"),
        Place("Clock", app: "clock-alarm://"),
        Place("FaceTime", app: "facetime://"),
        Place("Files", app: "shareddocuments://"),
        Place("Find My", app: "findmy://"),
        Place("Health", app: "x-apple-health://"),
        Place("Home", app: "com.apple.home://"),
        Place("Mail", app: "message://"),
        Place("Maps", app: "maps://", search: "maps://?q={}", site: "https://maps.apple.com/", siteSearch: "https://maps.apple.com/?q={}"),
        Place("Messages", app: "sms://"),
        Place("Music", app: "music://", search: "music://music.apple.com/search?term={}"),
        Place("News", app: "applenews://"),
        Place("Notes", app: "mobilenotes://"),
        Place("Photos", app: "photos-redirect://"),
        Place("Podcasts", app: "podcasts://", search: "podcasts://search?term={}"),
        Place("Reminders", app: "x-apple-reminderkit://"),
        Place("Safari", app: "x-web-search://", search: "x-web-search://?{}"),
        Place("Settings", app: "App-prefs://"),
        Place("Shortcuts", app: "shortcuts://"),
        Place("Stocks", app: "stocks://"),
        Place("Voice Memos", app: "voicememos://"),
        Place("Wallet", app: "shoebox://"),
        Place("Weather", app: "weather://"),

        Place("Amazon", app: "com.amazon.mobile.shopping://", site: "https://www.amazon.com", siteSearch: "https://www.amazon.com/s?k={}"),
        Place("ChatGPT", app: "chatgpt://", site: "https://chatgpt.com", siteSearch: "https://chatgpt.com/?q={}"),
        Place("Chrome", app: "googlechrome://", search: "googlechromes://www.google.com/search?q={}"),
        Place("Claude", app: "claude://", site: "https://claude.ai"),
        Place("Discord", app: "discord://", site: "https://discord.com/app"),
        Place("Facebook", app: "fb://", site: "https://www.facebook.com", siteSearch: "https://www.facebook.com/search/top?q={}"),
        Place("GitHub", app: "github://", site: "https://github.com", siteSearch: "https://github.com/search?q={}"),
        Place("Gmail", app: "googlegmail://", site: "https://mail.google.com"),
        Place("Google", app: "google://", site: "https://www.google.com", siteSearch: "https://www.google.com/search?q={}"),
        Place("Google Maps", app: "comgooglemaps://", search: "comgooglemaps://?q={}", site: "https://www.google.com/maps",
              siteSearch: "https://www.google.com/maps/search/{}"),
        Place("Instagram", app: "instagram://app", site: "https://www.instagram.com",
              siteSearch: "https://www.instagram.com/explore/search/keyword/?q={}"),
        Place("LinkedIn", app: "linkedin://", site: "https://www.linkedin.com",
              siteSearch: "https://www.linkedin.com/search/results/all/?keywords={}"),
        Place("Messenger", app: "fb-messenger://", site: "https://www.messenger.com"),
        Place("Netflix", app: "nflx://", search: "nflx://www.netflix.com/search?q={}", site: "https://www.netflix.com",
              siteSearch: "https://www.netflix.com/search?q={}"),
        Place("Obsidian", app: "obsidian://open", search: "obsidian://search?query={}"),
        Place("Prime Video", app: "aiv://", site: "https://www.primevideo.com", siteSearch: "https://www.primevideo.com/search?phrase={}"),
        Place("Reddit", app: "reddit://", site: "https://www.reddit.com", siteSearch: "https://www.reddit.com/search/?q={}"),
        Place("Shazam", app: "shazam://"),
        Place("Slack", app: "slack://open"),
        Place("Spotify", app: "spotify://", search: "spotify:search:{}", site: "https://open.spotify.com",
              siteSearch: "https://open.spotify.com/search/{}"),
        Place("Teams", app: "msteams://"),
        Place("Telegram", app: "tg://"),
        Place("TikTok", app: "snssdk1233://", site: "https://www.tiktok.com", siteSearch: "https://www.tiktok.com/search?q={}"),
        Place("Uber", app: "uber://", site: "https://m.uber.com"),
        Place("WhatsApp", app: "whatsapp://"),
        Place("Wikipedia", app: "wikipedia://", site: "https://www.wikipedia.org",
              siteSearch: "https://en.wikipedia.org/w/index.php?search={}"),
        Place("X", app: "twitter://", search: "twitter://search?query={}", site: "https://x.com", siteSearch: "https://x.com/search?q={}"),
        Place("YouTube", app: "youtube://", search: "youtube://results?search_query={}", site: "https://www.youtube.com",
              siteSearch: "https://www.youtube.com/results?search_query={}"),
        Place("Zoom", app: "zoomus://"),
    ]

    private static let also = ["twitter": "X", "insta": "Instagram", "whats app": "WhatsApp", "what's app": "WhatsApp", "apple maps": "Maps",
                               "apple music": "Music", "photo": "Photos", "gallery": "Photos", "camera roll": "Photos", "email": "Mail",
                               "e-mail": "Mail", "text messages": "Messages", "browser": "Safari", "alarm": "Clock", "alarms": "Clock",
                               "amazon prime": "Prime Video", "fb": "Facebook", "you tube": "YouTube", "git hub": "GitHub",
                               "microsoft teams": "Teams", "google chrome": "Chrome", "chat gpt": "ChatGPT", "app store": "App Store"]

    /// The place of this name, among those that the user added too.
    static func named(_ said: String, added: [Place] = []) -> Place? {
        let name = said.core.replacing(#"^(?:the|my) | (?:app|website|site|page)$"#, with: "")
        let real = also[name.lowercased()] ?? name
        return (added + all).first { $0.name.bare == real.bare }
    }
}
