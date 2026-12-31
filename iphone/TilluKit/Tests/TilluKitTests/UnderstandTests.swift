import Foundation
import Testing
@testable import TilluKit

/// Thursday, 31 December 2026, 14:30 in Sydney.
let sydney: Calendar = {
    var calendar = Calendar(identifier: .gregorian)
    calendar.timeZone = TimeZone(identifier: "Australia/Sydney")!
    return calendar
}()
let now = sydney.date(from: DateComponents(year: 2026, month: 12, day: 31, hour: 14, minute: 30))!

func at(_ month: Int, _ day: Int, _ hour: Int, _ minute: Int = 0) -> Date {
    sydney.date(from: DateComponents(year: month == 12 ? 2026 : 2027, month: month, day: day, hour: hour, minute: minute))!
}
func on(_ month: Int, _ day: Int, _ hour: Int, _ minute: Int = 0) -> When { When(date: at(month, day, hour, minute), hasHour: true) }
func on(_ month: Int, _ day: Int) -> When { When(date: at(month, day, 0), hasHour: false) }
func place(_ name: String) -> Place { Places.named(name)! }
func read(_ said: String, player: String? = nil) -> Reading? { Understand(now: now, calendar: sydney, shortcuts: ["Wi-Fi off", "Gym time"], player: player).read(said) }

@Test(arguments: [
    ("Set a timer for 5 minutes", 300), ("Hey, can you set a timer for ten minutes please?", 600), ("start a 20 minute timer", 1200),
    ("timer for an hour and a half", 5400), ("set a timer for 1 hour and 15 minutes", 4500), ("90 second timer", 90),
    ("set a timer for half an hour", 1800), ("wake me up in twenty five minutes", 1500), ("count down from 10 seconds", 10),
])
func timers(said: String, seconds: Int) { #expect(read(said) == .acts([.timer(seconds: seconds)])) }

@Test(arguments: [
    ("set an alarm for 7 am", at(1, 1, 7)), ("wake me up at 6:30 tomorrow", at(1, 1, 6, 30)), ("alarm at 4", at(12, 31, 16)),
    ("set an alarm for half past six", at(12, 31, 18, 30)), ("wake me at quarter to 7 tomorrow morning", at(1, 1, 6, 45)),
    ("set an alarm for 10 pm", at(12, 31, 22)), ("set a 5 am alarm", at(1, 1, 5)), ("set an alarm for seven", at(12, 31, 19)),
    ("wake me up at noon", at(1, 1, 12)), ("set an alarm for Saturday at 8", at(1, 2, 8)),
])
func alarms(said: String, date: Date) { #expect(read(said) == .acts([.alarm(When(date: date, hasHour: true))])) }

@Test(arguments: [
    ("remind me every day at 9 am to drink water", Act.reminder(text: "Drink water", when: When(date: at(1, 1, 9), hasHour: true, again: .daily))),
    ("remind me every day at 8 pm to stretch", .reminder(text: "Stretch", when: When(date: at(12, 31, 20), hasHour: true, again: .daily))),
    ("set an alarm for every weekday at 7", .alarm(When(date: at(1, 1, 7), hasHour: true, again: .weekdays))),
    ("put gym in my calendar every Monday at 6", .event(title: "Gym", when: When(date: at(1, 4, 18), hasHour: true, again: .weekly))),
    ("remind me on Sundays to call grandma", .reminder(text: "Call grandma", when: When(date: at(1, 3, 0), hasHour: false, again: .weekly))),
    ("schedule a meeting with Sam and Anna next Friday from 2 to 3", .event(title: "Meeting with Sam and Anna", when: on(1, 8, 14))),
    ("schedule training tomorrow from 9 to 11:30", .event(title: "Training", when: on(1, 1, 9), minutes: 150)),
    ("remind me next Tuesday to pay rent", .reminder(text: "Pay rent", when: on(1, 5))),
    ("start a five minute timer for the eggs", .timer(seconds: 300, name: "Eggs")), ("set a pasta timer for 9 minutes", .timer(seconds: 540, name: "Pasta")),
    ("how much time is left on my timer", .timeLeft), ("what's on my calendar tomorrow", .agenda(at(1, 1, 0))), ("what do I have on Monday", .agenda(at(1, 4, 0))),
    ("what's on my calendar", .agenda(at(12, 31, 0))), ("what are my reminders", .reminders), ("where is the closest pharmacy", .search(place("Maps"), query: "pharmacy")),
    ("find a coffee shop near me", .search(place("Maps"), query: "coffee shop")), ("order an Uber to the airport", .open(place("Uber"))), ("note to self: buy flowers", .note("Buy flowers")),
] as [(String, Act)])
func moreWaysToSayIt(said: String, act: Act) { #expect(read(said) == .acts([act])) }

@Test(arguments: [
    ("Remind me to call mom tomorrow at 6 pm", "Call mom", on(1, 1, 18)), ("remind me to buy bread", "Buy bread", nil),
    ("remind me tomorrow at 6 to water the plants", "Water the plants", on(1, 1, 18)),
    ("remind me in 20 minutes to check the oven", "Check the oven", on(12, 31, 14, 50)),
    ("add milk to my shopping list", "Milk", nil), ("remind me on Friday to pay rent", "Pay rent", on(1, 1)),
    ("remind me to renew the car on 15 January", "Renew the car", on(1, 15)), ("add a reminder to feed the cat tonight", "Feed the cat", on(12, 31, 20)),
    ("remind me about the 9 am meeting tomorrow at 8", "The 9 am meeting", on(1, 1, 8)), ("remind me to buy milk and eggs", "Buy milk and eggs", nil),
    ("remind me to call mom and text dad", "Call mom and text dad", nil), ("remind me to take 2 tablets at 9 pm", "Take 2 tablets", on(12, 31, 21)),
    ("remind me to pick up the parcel by 5", "Pick up the parcel", on(12, 31, 17)), ("put eggs on the to-do list", "Eggs", nil),
] as [(String, String, When?)])
func reminders(said: String, text: String, when: When?) { #expect(read(said) == .acts([.reminder(text: text, when: when)])) }

@Test(arguments: [
    ("Add an event tomorrow at 3 pm called Dentist", "Dentist", on(1, 1, 15)), ("schedule lunch with Sam on Monday at 12:30", "Lunch with Sam", on(1, 4, 12, 30)),
    ("add dentist to my calendar for Tuesday at 10", "Dentist", on(1, 5, 10)), ("set up a meeting with Priya tomorrow at 11 am", "Meeting with Priya", on(1, 1, 11)),
    ("put mum's birthday in my calendar on 3 March", "Mum's birthday", on(3, 3)),
])
func events(said: String, title: String, when: When) { #expect(read(said) == .acts([.event(title: title, when: when)])) }

@Test(arguments: [
    ("open Spotify", Act.open(place("Spotify"))), ("Open the YouTube app", .open(place("YouTube"))), ("launch insta", .open(place("Instagram"))),
    ("take me to settings", .open(place("Settings"))), ("what's the weather like tomorrow", .open(place("Weather"))), ("WhatsApp", .open(place("WhatsApp"))),
    ("open bbc.co.uk", .web(URL(string: "https://bbc.co.uk")!)), ("go to github dot com", .web(URL(string: "https://github.com")!)),
    ("search YouTube for lofi beats", .search(place("YouTube"), query: "lofi beats")), ("open YouTube and search for doomsday trailer", .search(place("YouTube"), query: "doomsday trailer")),
    ("find running shoes on Amazon", .search(place("Amazon"), query: "running shoes")), ("google best ramen in Sydney", .search(place("Google"), query: "best ramen in Sydney")),
    ("find a hotel in Rome", .search(place("Google"), query: "a hotel in Rome")), ("play Bohemian Rhapsody on Spotify", .search(place("Spotify"), query: "Bohemian Rhapsody")),
    ("watch the doomsday trailer", .search(place("YouTube"), query: "the doomsday trailer")), ("search for street food on Instagram", .search(place("Instagram"), query: "street food")),
    ("open Spotify and play some jazz", .search(place("Spotify"), query: "jazz")), ("directions to Bondi Beach", .directions(to: "Bondi Beach", how: .car)), ("navigate home", .directions(to: "home", how: .car)),
    ("how do I get to Central Station by train", .directions(to: "Central Station", how: .transit)), ("walk to the library", .directions(to: "the library", how: .walk)),
    ("take me home", .directions(to: "home", how: .car)), ("how far is it to Newcastle", .directions(to: "Newcastle", how: .car)),
    ("call mum", .call("mum", video: false)), ("ring Sam Patel on speaker", .call("Sam Patel", video: false)), ("facetime Priya", .call("Priya", video: true)),
    ("give dad a call", .call("dad", video: false)), ("call 0412 345 678", .call("0412 345 678", video: false)),
    ("text Sam I'm running late", .message(to: "Sam", text: "I'm running late", app: nil)), ("send a message to Sam Lee saying see you at 5", .message(to: "Sam Lee", text: "See you at 5", app: nil)),
    ("tell my wife I'm on my way", .message(to: "my wife", text: "I'm on my way", app: nil)), ("whatsapp Priya saying happy new year", .message(to: "Priya", text: "Happy new year", app: place("WhatsApp"))),
    ("send Priya a message on WhatsApp saying hello", .message(to: "Priya", text: "Hello", app: place("WhatsApp"))), ("let Sam know that dinner is ready", .message(to: "Sam", text: "Dinner is ready", app: nil)),
    ("email Anna about the trip", .mail(to: "Anna", text: "The trip")), ("write an email to Anna", .mail(to: "Anna", text: "")),
    ("turn on the torch", .torch(true)), ("flashlight off", .torch(false)), ("torch", .torch(true)), ("set the brightness to 30 percent", .brightness(.to(30))),
    ("make it brighter", .brightness(.up)), ("pause the music", .music(.pause)), ("next song", .music(.next)), ("how much battery do I have left", .battery),
    ("take a note saying the code is 4711", .note("The code is 4711")), ("note that Sam likes tea", .note("Sam likes tea")), ("make a note: buy a new bulb", .note("Buy a new bulb")),
    ("cancel the timer", .cancelTimer), ("turn off my alarms", .cancelAlarms), ("run my gym time shortcut", .shortcut("Gym time")), ("gym time", .shortcut("Gym time")),
    ("turn off wifi", .shortcut("Wi-Fi off")), ("run the shortcut called Lights out", .shortcut("Lights out")),
] as [(String, Act)])
func others(said: String, act: Act) { #expect(read(said) == .acts([act])) }

@Test func playingAsksOnceWhere() {
    #expect(read("play some jazz") == .ask("On Spotify, YouTube or Music?", whole: "play jazz on {}"))
    #expect(read("play some jazz", player: "Spotify") == .acts([.search(place("Spotify"), query: "jazz")]))
}

@Test(arguments: [
    ("set a timer", "For how long?"), ("set an alarm", "For what time?"), ("remind me", "What should I remind you of?"), ("call", "Who?"),
    ("take a note", "What should the note say?"), ("text Sam", "What should it say?"), ("send a message", "Who is it for?"), ("open", "What should I open?"),
    ("add an event called Gym", "When is it?"), ("search", "What should I search for?"), ("set an alarm for tomorrow", "At what time?"),
])
func whatIsMissing(said: String, question: String) {
    guard case .ask(question, _)? = read(said) else { Issue.record("\(said): \(String(describing: read(said)))"); return }
}

@Test(arguments: [("what is 25 times 48", "25 × 48 = 1,200"), ("20 percent of 340", "20% of 340 = 68"), ("what's 7 divided by 2", "7 ÷ 2 = 3.5"),
                  ("5 divided by 0", "Nothing can be divided by zero."), ("what time is it", "It's 2:30 pm."), ("what day is it", "It's Thursday, 31 December.")])
func answers(said: String, text: String) { #expect(read(said) == .say(text)) }

@Test(arguments: ["turn on bluetooth", "turn off low power mode", "close Instagram", "tap the like button", "scroll down", "take a screenshot", "open Frobnicator", "volume up", "read my messages", "remind me when I get home to feed the dog",
                  "turn off the lights"])
func whatAppleDoesNotAllowIsSaid(said: String) {
    guard case .say(let why)? = read(said) else { Issue.record("\(said): \(String(describing: read(said)))"); return }
    #expect(why.contains("Apple") || why.contains("shortcut") || why.contains("not at a place"))
}

@Test(arguments: ["why is the sky blue", "write me a poem about rain", "what's the capital of France", "I feel tired", "2026-12-31", "0412 345 678",
                  "the meeting was fine", "tell me a joke", "hello"])
func theRestIsLeftToTheModel(said: String) { #expect(read(said) == nil) }

@Test func severalAtOnce() {
    #expect(read("set a timer for 5 minutes and open Spotify") == .acts([.timer(seconds: 300), .open(place("Spotify"))]))
    #expect(read("turn on the torch, call mum") == .acts([.torch(true), .call("mum", video: false)]))
    #expect(read("remind me to buy milk and open Notes") == .acts([.reminder(text: "Buy milk", when: nil), .open(place("Notes"))]))
    #expect(read("text Sam I'm late and call me") == .acts([.message(to: "Sam", text: "I'm late and call me", app: nil)]))
}

@Test func linksAreWritten() {
    #expect(place("Spotify").links(query: "AC/DC & co").map(\.absoluteString) == ["spotify:search:AC%2FDC%20%26%20co", "https://open.spotify.com/search/AC%2FDC%20%26%20co"])
    for each in Places.all {
        #expect(!each.links().isEmpty, "\(each.name)")
        if each.appSearch != nil || each.siteSearch != nil { #expect(each.links(query: "a b").count == [each.appSearch, each.siteSearch].compactMap { $0 }.count, "\(each.name)") }
    }
    #expect(Set(Places.all.map(\.name.bare)).count == Places.all.count)
}
