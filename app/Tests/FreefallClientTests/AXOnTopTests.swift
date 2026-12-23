import CoreGraphics
import Foundation
import Testing
@testable import FreefallClient

/// Whole-screen element lists leave out what sits behind another window: a
/// click at its place would land on that window.
@Suite struct AXOnTopTests {
    typealias Window = AXSearch.OnScreenWindow
    static let front = CGRect(x: 0, y: 0, width: 200, height: 200)
    static let back = CGRect(x: 100, y: 100, width: 300, height: 300)
    static let both = CGPoint(x: 150, y: 150)

    func covered(_ p: CGPoint, stack: [Window], windows: [CGRect] = [front, back], index: Int?) -> Bool {
        AXSearch.isCovered(p, pid: 1, stack: stack, appWindows: windows) { index }
    }

    @Test func anElementBehindAnotherWindowOfTheSameAppIsCovered() {
        let stack = [Window(pid: 1, rect: Self.front), Window(pid: 1, rect: Self.back)]
        #expect(covered(Self.both, stack: stack, index: 1))
        #expect(!covered(Self.both, stack: stack, index: 0))
        #expect(!covered(CGPoint(x: 350, y: 350), stack: stack, index: 1))
    }

    @Test func anotherAppsWindowOnTopCoversIt() {
        let stack = [Window(pid: 2, rect: Self.front), Window(pid: 1, rect: Self.back)]
        #expect(covered(Self.both, stack: stack, windows: [Self.back], index: 0))
        #expect(!covered(CGPoint(x: 350, y: 350), stack: stack, windows: [Self.back], index: 0))
    }

    @Test func aPopoverOfTheAppDoesNotHideItsOwnItems() {
        let popover = CGRect(x: 140, y: 140, width: 40, height: 40)
        let stack = [Window(pid: 1, rect: popover), Window(pid: 1, rect: Self.front), Window(pid: 1, rect: Self.back)]
        #expect(!covered(Self.both, stack: stack, index: 0))
    }

    /// The window list of a real Mac: a notch app (layer 27), the menu bar
    /// (24) and the Dock (20) sit over the whole screen and let clicks
    /// through. Counting them hid every element.
    @Test func theDocksWindowOverTheWholeScreenHidesNothing() {
        let screen = CGRect(x: 0, y: 0, width: 1280, height: 832)
        func row(_ pid: Int32, layer: Int, _ r: CGRect) -> [String: Any] {
            [kCGWindowOwnerPID as String: NSNumber(value: pid), kCGWindowLayer as String: NSNumber(value: layer),
             kCGWindowBounds as String: r.dictionaryRepresentation]
        }
        let stack = AXSearch.onScreenWindows(
            [row(3, layer: 27, screen), row(4, layer: 24, screen), row(5, layer: 20, screen), row(9, layer: 0, screen),
             row(1, layer: 0, Self.front)], own: 9)
        #expect(stack == [Window(pid: 1, rect: Self.front)])
        #expect(!covered(Self.both, stack: stack, windows: [Self.front], index: 0))
    }

    @Test func noAppIsNoPasswordManager() {
        #expect(!AXSearch.isPasswordManager(nil))
    }
}
