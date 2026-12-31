import Foundation
import Testing
@testable import TilluKit

/// Says one thing after the other, and gives the last reply.
@discardableResult
func say(_ talk: inout Talk, _ all: String..., after seconds: TimeInterval = 5) -> Reply {
    var reply = Reply.undo
    for (n, said) in all.enumerated() { reply = talk.hear(said, now: now.addingTimeInterval(Double(n) * seconds), calendar: sydney) }
    return reply
}
func after(_ all: [String]) -> Reply {
    var talk = Talk()
    var reply = Reply.undo
    for (n, said) in all.enumerated() { reply = talk.hear(said, now: now.addingTimeInterval(Double(n) * 5), calendar: sydney) }
    return reply
}

@Test(arguments: [
    (["set a timer for 5 minutes", "make it 10"], .act([.timer(seconds: 600)], instead: true)),
    (["set a timer for 5 minutes", "no, 20 seconds"], .act([.timer(seconds: 20)], instead: true)),
    (["set a timer for 5 minutes", "half an hour"], .act([.timer(seconds: 1800)], instead: true)),
    (["set a timer for 5 minutes", "cancel it"], .undo), (["set a timer for 5 minutes", "again"], .act([.timer(seconds: 300)], instead: false)),
    (["set an alarm for 7 am", "no, 6:30 am"], .act([.alarm(When(date: at(1, 1, 6, 30), hasHour: true))], instead: true)),
    (["remind me to call mom tomorrow at 6 pm", "no, at 7"], .act([.reminder(text: "Call mom", when: on(1, 1, 19))], instead: true)),
    (["remind me to call mom tomorrow at 6 pm", "make it 7:30"], .act([.reminder(text: "Call mom", when: on(1, 1, 19, 30))], instead: true)),
    (["remind me to call mom tomorrow at 6 pm", "actually on Saturday"], .act([.reminder(text: "Call mom", when: on(1, 2, 18))], instead: true)),
    (["remind me to call mom tomorrow at 6 pm", "no, dad"], .act([.reminder(text: "Call dad", when: on(1, 1, 18))], instead: true)),
    (["remind me to buy bread", "no, milk"], .act([.reminder(text: "Buy milk", when: nil)], instead: true)),
    (["remind me to buy bread", "tomorrow at 9 am"], .act([.reminder(text: "Buy bread", when: on(1, 1, 9))], instead: true)),
    (["remind me to buy bread", "and call dad"], .act([.reminder(text: "Call dad", when: nil)], instead: false)),
    (["remind me to buy bread", "and set a timer for 5 minutes"], .act([.timer(seconds: 300)], instead: false)),
    (["remind me every day at 9 am to drink water", "no, at 10"], .act([.reminder(text: "Drink water", when: When(date: at(1, 1, 10), hasHour: true, again: .daily))], instead: true)),
    (["start a five minute timer for the eggs", "make it 6"], .act([.timer(seconds: 360, name: "Eggs")], instead: true)),
    (["add an event tomorrow at 3 pm called Dentist", "no, at 4"], .act([.event(title: "Dentist", when: on(1, 1, 16))], instead: true)),
    (["open Spotify", "no, YouTube"], .act([.open(place("YouTube"))], instead: true)), (["open Spotify", "I meant Music"], .act([.open(place("Music"))], instead: true)),
    (["open Spotify", "and Notes"], .act([.open(place("Notes"))], instead: false)), (["open Spotify", "YouTube instead"], .act([.open(place("YouTube"))], instead: true)),
    (["search YouTube for lofi", "no, jazz"], .act([.search(place("YouTube"), query: "jazz")], instead: true)),
    (["search YouTube for lofi", "on Spotify"], .act([.search(place("Spotify"), query: "lofi")], instead: true)),
    (["search YouTube for lofi", "no, on Google"], .act([.search(place("Google"), query: "lofi")], instead: true)),
    (["directions to Bondi Beach", "by train"], .act([.directions(to: "Bondi Beach", how: .transit)], instead: true)),
    (["call mum", "no, dad"], .act([.call("dad", video: false)], instead: true)),
    (["text Sam I'm late", "no, to Anna"], .act([.message(to: "Anna", text: "I'm late", app: nil)], instead: true)),
    (["text Sam I'm late", "on WhatsApp"], .act([.message(to: "Sam", text: "I'm late", app: place("WhatsApp"))], instead: true)),
    (["turn on the torch", "turn it off"], .act([.torch(false)], instead: false)), (["make it brighter", "a bit more"], .act([.brightness(.up)], instead: false)),
    (["set the brightness to 30 percent", "no, 50"], .act([.brightness(.to(50))], instead: true)),
    (["open Spotify", "no"], .ask("What did you mean?")), (["open Spotify", "no", "YouTube"], .act([.open(place("YouTube"))], instead: true)),
    (["open Spotify", "no, set a timer for 5 minutes"], .act([.timer(seconds: 300)], instead: true)),
    (["open Spotify", "set a timer for 5 minutes"], .act([.timer(seconds: 300)], instead: false)),
    (["open Spotify", "thanks"], .say("You're welcome.")), (["open Spotify", "what did I just say"], .say("You asked: “open Spotify”.")),
] as [([String], Reply)])
func goingOn(said: [String], reply: Reply) { #expect(after(said) == reply) }

@Test(arguments: [
    (["set a timer", "ten minutes"], .act([.timer(seconds: 600)], instead: false)), (["set an alarm", "seven tomorrow"], .act([.alarm(When(date: at(1, 1, 7), hasHour: true))], instead: false)),
    (["remind me", "to buy milk"], .act([.reminder(text: "Buy milk", when: nil)], instead: false)),
    (["remind me tomorrow at 6", "call mom"], .act([.reminder(text: "Call mom", when: on(1, 1, 18))], instead: false)),
    (["text Sam", "I'm on my way"], .act([.message(to: "Sam", text: "I'm on my way", app: nil)], instead: false)),
    (["send a message", "Sam", "see you soon"], .act([.message(to: "Sam", text: "See you soon", app: nil)], instead: false)),
    (["call", "mum"], .act([.call("mum", video: false)], instead: false)), (["set a timer", "never mind"], .say("OK.")),
    (["add an event called Gym", "tomorrow at 5 pm"], .act([.event(title: "Gym", when: on(1, 1, 17))], instead: false)),
    (["set a timer", "open Spotify"], .act([.open(place("Spotify"))], instead: false)), (["set a timer", "thanks"], .say("You're welcome.")),
    (["set a timer", "until the bread is done"], .think("set a timer for until the bread is done")),
    (["play some jazz", "YouTube"], .act([.search(place("YouTube"), query: "jazz")], instead: false)),
    (["play some jazz", "Spotify", "play Queen"], .act([.search(place("Spotify"), query: "Queen")], instead: false)),
    (["set a timer and open Spotify", "5 minutes"], .act([.timer(seconds: 300), .open(place("Spotify"))], instead: false)),
] as [([String], Reply)])
func answering(said: [String], reply: Reply) { #expect(after(said) == reply) }

@Test func laterItIsSomethingElse() {
    var talk = Talk()
    #expect(say(&talk, "set a timer for 5 minutes", "make it 10", after: 400) == .think("make it 10"))
}

@Test func onlyOneThingCanLeaveTheApp() {
    #expect(after(["open Spotify and set a timer for 5 minutes"]) == .act([.timer(seconds: 300), .open(place("Spotify"))], instead: false))
    guard case .act(let acts, _) = after(["open Spotify and open Notes"]) else { Issue.record("nothing"); return }
    #expect(acts == [.open(place("Spotify"))])
}

@Test func routines() {
    var talk = Talk()
    say(&talk, "When I say morning, set a timer for 10 minutes, turn on the torch and open Spotify")
    #expect(talk.routines == ["morning": ["set a timer for 10 minutes", "turn on the torch", "open Spotify"]])
    #expect(say(&talk, "Morning.") == .act([.timer(seconds: 600), .torch(true), .open(place("Spotify"))], instead: false))
    #expect(say(&talk, "run my morning routine") == say(&talk, "morning"))
    #expect(say(&talk, "what routines do I have") == .say("Morning: set a timer for 10 minutes, turn on the torch, open Spotify"))
    say(&talk, "delete my morning routine")
    #expect(talk.routines.isEmpty)
    say(&talk, "set a timer for 5 minutes", "open Spotify", "save this as work")
    #expect(talk.routines == ["work": ["set a timer for 5 minutes", "open Spotify"]])
}

@Test func aRoutineIsReadAnewEachDay() {
    var talk = Talk()
    say(&talk, "when I say plan, remind me to stretch tomorrow at 9 am")
    let nextWeek = sydney.date(byAdding: .day, value: 7, to: now)!
    #expect(talk.hear("plan", now: nextWeek, calendar: sydney) == .act([.reminder(text: "Stretch", when: on(1, 8, 9))], instead: false))
}

@Test func whatCannotBeSaved() {
    var talk = Talk()
    for said in ["when I say torch, open Spotify", "when I say work, open Frobnicator", "when I say work, play some jazz"] { say(&talk, said) }
    #expect(talk.routines.isEmpty)
}

@Test func theModelOnlyWritesRequestsAndTheRulesDecide() {
    var talk = Talk()
    #expect(say(&talk, "I need to be up early, like six") == .think("I need to be up early, like six"))
    #expect(talk.hear(fromModel: "set an alarm for 6 am", for: "…", now: now, calendar: sydney) == .act([.alarm(When(date: at(1, 1, 6), hasHour: true))], instead: false))
    #expect(talk.hear(fromModel: "erase the phone", for: "clean up", now: now, calendar: sydney) == .say("I can't do that: “clean up”."))
}

@Test func itIsSavedAndReadBack() throws {
    var talk = Talk()
    say(&talk, "when I say morning, open Spotify", "remind me to buy bread")
    talk.shortcuts = ["Wi-Fi off"]
    var again = try JSONDecoder().decode(Talk.self, from: JSONEncoder().encode(talk))
    #expect(again == talk)
    #expect(say(&again, "tomorrow at 9 am") == .act([.reminder(text: "Buy bread", when: on(1, 1, 9))], instead: true))
}
