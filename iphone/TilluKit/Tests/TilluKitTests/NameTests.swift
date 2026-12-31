import Testing
@testable import TilluKit

@Test(arguments: [("Tillu, open Spotify", "open Spotify"), ("hey till you set a timer", "set a timer"), ("um Tilloo", ""), ("Tilu what time is it", "what time is it"),
                  ("Tillu. Tillu, call mum", "call mum"), ("Dillu open Maps", "open Maps")])
func theName(heard: String, rest: String) { #expect(Name.after(heard) == rest) }

@Test(arguments: ["open Spotify", "wait until you see it", "his name is Tillu", "the till is over there", "still you", "tell you what", "I will wait till you come"])
func notTheName(heard: String) { #expect(Name.after(heard) == nil) }

@Test func whoIsMeant() {
    let all = [Person(id: "1", name: "Sam Lee"), Person(id: "2", name: "Sam Patel"), Person(id: "3", name: "Mum"), Person(id: "4", name: "Priya Nair", nickname: "Pri"),
               Person(id: "5", name: "Samantha Jones")]
    #expect(People.named("Sam", in: all).map(\.id) == ["1", "2"])
    #expect(People.named("sam patel", in: all).map(\.id) == ["2"])
    #expect(People.named("my mom", in: all).map(\.id) == ["3"])
    #expect(People.named("pri", in: all).map(\.id) == ["4"])
    #expect(People.named("Saman", in: all).map(\.id) == ["5"])
    #expect(People.named("Bob", in: all).isEmpty)
    #expect(People.number("0412 345 678") == "0412345678" && People.number("Sam") == nil && People.number("+61 412") == "+61412")
    let names = ["Sam Lee", "Sam Patel"]
    #expect(People.chosen("the second one", among: names) == 1 && People.chosen("Patel", among: names) == 1 && People.chosen("Sam", among: names) == nil)
    #expect(People.chosen("Sam Lee", among: names) == 0 && People.chosen("the third", among: names) == nil && People.chosen("two", among: names) == 1)
}
