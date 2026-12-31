import Foundation

/// Hears its own name in what was written down: "Tillu", "Tilu", "Tilloo" or "Till you".
public enum Name {
    private static let like = #"(?:hey |ok |okay |hi )?[td]h?(?:i|ee|ie|y)l+(?: ?(?:u|uu|oo|o|ou|ew|ue|yu|you|lu|loo)h?)\b"#

    /// What follows the name, "" when nothing does yet, nil when it was not said. "Until you" is not the name.
    public static func after(_ heard: String) -> String? {
        let text = heard.replacingOccurrences(of: "’", with: "'")
        guard let name = try? NSRegularExpression(pattern: "(?<![\\w'])\(like)", options: .caseInsensitive),
              let found = name.matches(in: text, range: NSRange(text.startIndex..., in: text)).last,
              let range = Range(found.range, in: text) else { return nil }
        let before = text[..<range.lowerBound]
        guard !String(before).has(#"\b(?:i.?m|am|is|called|about|named|wait|not) *$"#) else { return nil }  // someone talks about it
        return text[range.upperBound...].trimmingCharacters(in: CharacterSet(charactersIn: " ,.!?"))
    }
}

/// Someone in the user's contacts.
public struct Person: Equatable, Identifiable {
    public let id: String
    public let name: String
    public let nickname: String
    public let numbers: [String]
    public let addresses: [String]

    public init(id: String, name: String, nickname: String = "", numbers: [String] = [], addresses: [String] = []) {
        (self.id, self.name, self.nickname, self.numbers, self.addresses) = (id, name, nickname, numbers, addresses)
    }
}

public enum People {
    private static let family = [["mum", "mom", "mummy", "mommy", "mother", "amma"], ["dad", "daddy", "father", "nanna", "papa"],
                                 ["grandma", "granny", "nana", "grandmother"], ["grandpa", "grandad", "grandfather"]]

    /// Those that a name means, best first: the whole name, then a first or last name, then one that begins like it.
    public static func named(_ said: String, in all: [Person]) -> [Person] {
        let want = said.replacing(#"^my "#, with: "").bare
        guard !want.isEmpty else { return [] }
        let same = family.first { $0.contains(want) } ?? [want]
        for fits in [{ (p: Person) in same.contains(p.name.bare) || same.contains(p.nickname.bare) },
                     { p in p.name.split(separator: " ").contains { same.contains(String($0).bare) } },
                     { p in want.count > 2 && p.name.split(separator: " ").contains { String($0).bare.hasPrefix(want) } }] {
            let found = all.filter(fits)
            if !found.isEmpty { return found }
        }
        return []
    }

    /// A number that was said instead of a name, or nil.
    public static func number(_ said: String) -> String? {
        let digits = said.filter { $0.isNumber || $0 == "+" }
        return digits.count >= 3 && said.allSatisfy { $0.isNumber || " +-().".contains($0) } ? digits : nil
    }

    /// The one that an answer means: "the second one", "Sam Lee".
    public static func chosen(_ answer: String, among all: [String]) -> Int? {
        let said = answer.core.lowercased()
        let order = [["first", "one", "1"], ["second", "two", "2"], ["third", "three", "3"], ["fourth", "four", "4"], ["fifth", "five", "5"]]
        if let same = all.firstIndex(where: { $0.bare == said.bare }) { return same }
        let words = said.split(separator: " ").map(String.init)
        if said.has("\\blast\\b") { return all.indices.last }
        if let n = order.indices.first(where: { words.contains(order[$0][0]) }) ?? (words.count == 1 ? order.indices.first { order[$0].contains(said) } : nil) {
            return all.indices.contains(n) ? n : nil
        }
        let holds = all.indices.filter { n in words.filter { $0.count > 1 && !["the", "one"].contains($0) }.contains { all[n].bare.contains($0.bare) } }
        return holds.count == 1 ? holds[0] : nil
    }
}
