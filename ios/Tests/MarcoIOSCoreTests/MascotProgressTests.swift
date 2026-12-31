// Copyright (C) 2026 Pilipala. SPDX-License-Identifier: GPL-3.0-only

import Foundation
import XCTest
@testable import MarcoIOSCore

final class MascotProgressTests: XCTestCase {
    func testOneDrawAndAllMilestones() throws {
        let ids = UserProfile.presetAvatarIds
        var fresh = MascotProgress()
        XCTAssertNil(fresh.selected)
        XCTAssertFalse(fresh.choose(ids[0]))
        let first = try XCTUnwrap(fresh.drawStarter())
        XCTAssertEqual(fresh.drawStarter(), first)
        XCTAssertEqual(ids.filter { fresh.canChoose($0) }, [first])
        for starter in ids {
            for (id, hours) in zip(ids.filter { $0 != starter }, [10, 50, 100, 200, 300, 500, 888]) {
                let legacy = #"{"starter":"\#(starter)","selected":"\#(id)","milliseconds":\#(hours * 3600000 - 1),"completed":["legacy"]}"#
                var state = try JSONDecoder().decode(MascotProgress.self, from: Data(legacy.utf8)).snapshot()
                XCTAssertEqual(state.selected, starter)
                XCTAssertEqual(state.hoursRequired(for: id), hours)
                XCTAssertFalse(state.choose(id))
                state.record(milliseconds: 1)
                XCTAssertTrue(state.choose(id))
                XCTAssertEqual(state.drawStarter(), starter)
                XCTAssertEqual(state.selected, id)
                let saved = try JSONEncoder().encode(state)
                XCTAssertEqual(try JSONDecoder().decode(MascotProgress.self, from: saved), state)
            }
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
