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

    @Test func aMenuOrPopoverOfTheAppDoesNotHideItsOwnItems() {
        let menu = CGRect(x: 140, y: 140, width: 40, height: 40)
        let stack = [Window(pid: 1, rect: menu), Window(pid: 1, rect: Self.front), Window(pid: 1, rect: Self.back)]
        #expect(!covered(Self.both, stack: stack, index: 0))
    }

    @Test func invisibleAndOwnWindowsAreNotInTheStack() {
        func row(_ pid: Int32, alpha: Double) -> [String: Any] {
            [kCGWindowOwnerPID as String: NSNumber(value: pid), kCGWindowAlpha as String: NSNumber(value: alpha),
             kCGWindowBounds as String: Self.front.dictionaryRepresentation]
        }
        let got = AXSearch.onScreenWindows([row(9, alpha: 1), row(2, alpha: 0), row(1, alpha: 1)], own: 9)
        #expect(got == [Window(pid: 1, rect: Self.front)])
    }

    @Test func noAppIsNoPasswordManager() {
        #expect(!AXSearch.isPasswordManager(nil))
    }
}
