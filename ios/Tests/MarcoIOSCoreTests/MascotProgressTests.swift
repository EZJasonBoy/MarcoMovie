// Copyright (C) 2026 Pilipala. SPDX-License-Identifier: GPL-3.0-only

import Foundation
import XCTest
@testable import MarcoIOSCore

final class MascotProgressTests: XCTestCase {
    func testPlainGhostAndFixedWardrobeMilestones() throws {
        let ids = MascotProgress.wardrobeIDs
        XCTAssertEqual(Set(ids), Set(UserProfile.presetAvatarIds))
        XCTAssertEqual(ids.count, 8)
        XCTAssertEqual(ids[1], "avatar_punk_6")
        var fresh = MascotProgress()
        XCTAssertNil(fresh.selected)
        XCTAssertFalse(fresh.choose(ids[0]))
        XCTAssertEqual(fresh.drawStarter(), MascotProgress.plainID)
        XCTAssertEqual(fresh.drawStarter(), ids[0])
        XCTAssertEqual(ids.filter { fresh.canChoose($0) }, [ids[0]])
        XCTAssertNil(fresh.hoursRequired(for: ids[0]))
        for (offset, hours) in [10, 50, 100, 200, 300, 500, 888].enumerated() {
            var state = MascotProgress(milliseconds: hours * 3_600_000 - 1)
            XCTAssertEqual(state.drawStarter(), ids[0])
            let id = ids[offset + 1]
            XCTAssertEqual(state.hoursRequired(for: id), hours)
            XCTAssertFalse(state.choose(id))
            state.record(milliseconds: 1)
            XCTAssertTrue(state.choose(id))
            XCTAssertEqual(state.drawStarter(), ids[0])
            XCTAssertEqual(state.selected, id)
            let saved = try JSONEncoder().encode(state)
            let restored = try JSONDecoder().decode(MascotProgress.self, from: saved)
            XCTAssertEqual(restored, state)
            XCTAssertEqual(ids.filter { restored.canChoose($0) }, Array(ids.prefix(offset + 2)))
            XCTAssertTrue(state.choose(ids[0]))
            let privateState = restored.snapshot(privateChoice: state)
            XCTAssertEqual(privateState.milliseconds, 0)
            XCTAssertEqual(privateState.selected, ids[0])
            XCTAssertTrue(privateState.canChoose(id))
        }
    }

    func testMigrationPreservesPreviouslyEarnedOutfitsOnlyOnce() throws {
        let ids = UserProfile.presetAvatarIds
        for first in ids {
            let earned = Array(ids.filter { $0 != first }.prefix(2))
            let selected = earned[1]
            let legacy = #"{"starter":"\#(first)","selected":"\#(selected)","milliseconds":180000000}"#
            var state = try JSONDecoder().decode(MascotProgress.self, from: Data(legacy.utf8)).snapshot()
            XCTAssertEqual(state.selected, selected)
            XCTAssertEqual(state.drawStarter(), first)
            XCTAssertTrue(state.canChoose(MascotProgress.plainID))
            XCTAssertTrue(earned.allSatisfy { state.canChoose($0) })
            XCTAssertFalse(state.canChoose("unknown"))
            let saved = try JSONEncoder().encode(state)
            XCTAssertEqual(try JSONDecoder().decode(MascotProgress.self, from: saved), state)
        }
    }

    func testStorageRejectsStaleOrPrivatePlaybackAndPersistsChoice() throws {
        let directory = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        let suite = UUID().uuidString
        let defaults = try XCTUnwrap(UserDefaults(suiteName: suite))
        let store = IOSStorageManager(storageDirectory: directory, keychain: InMemoryKeychainStore(), defaults: defaults)
        defer {
            store.flushPendingDiskWrites()
            try? FileManager.default.removeItem(at: directory)
            defaults.removePersistentDomain(forName: suite)
        }
        let config = CmsConfig()
        let item = WatchHistoryItem(site: "emby://public", id: "series", title: "Movie", position: 4_000_000)
        let credits = ViewingCredits(workID: "work", genres: [], actors: [], directors: [])
        func sample() {
            store.recordViewing(item, credits: credits, milliseconds: 60_000, ending: Date(),
                                config: config)
        }
        let ids = UserProfile.presetAvatarIds
        sample()
        let first = try XCTUnwrap(store.drawMascot(config: config, inPrivateSpace: false))
        XCTAssertNil(store.drawMascot(config: config, inPrivateSpace: false))
        XCTAssertTrue(store.chooseMascot(first, config: config, inPrivateSpace: false))
        store.upsertWatchHistory(item)
        sample()
        store.setActiveSpace(isPrivate: true)
        sample()
        XCTAssertFalse(store.chooseMascot(ids[0], config: config, inPrivateSpace: false))
        XCTAssertEqual(store.mascotProgress(config: config).selected, first)
        XCTAssertNil(store.drawMascot(config: config, inPrivateSpace: true))
        XCTAssertEqual(store.mascotProgress(config: config).milliseconds, 0)
        store.setActiveSpace(isPrivate: false)
        store.clearWatchHistory()
        store.loadFromDisk()
        XCTAssertEqual(store.mascotProgress(config: config).selected, first)
        XCTAssertEqual(store.mascotProgress(config: config).milliseconds, 60_000)
    }
}
