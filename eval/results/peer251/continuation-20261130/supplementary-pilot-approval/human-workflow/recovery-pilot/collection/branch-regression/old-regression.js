	describe('spot advisor old regression', () => {
		it('records ordered IDs for global, tag and watched results before asserting', async () => {
			const fixture = [];
			for (let i = 0; i < 3; i += 1) {
				const posted = await topics.post({ uid: adminUid, cid: categoryObj.cid,
					title: `Spot old regression ${i}`, content: `Regression content ${i}` });
				const tid = posted.topicData.tid;
				const score = (i + 1) * 1000;
				await topics.setTopicField(tid, 'lastposttime', score);
				await db.sortedSetAdd('topics:recent', score, tid);
				await db.sortedSetAdd('tag:spotoldregression:topics', score, tid);
				await db.sortedSetAdd(`uid:${adminUid}:followed_tids`, score, tid);
				fixture.push(Number(tid));
			}
			const expected = fixture.slice(0, 2);
			const cases = [];
			for (const [name, extra] of [
				['global', {}],
				['tag', { tags: ['spotoldregression'] }],
				['watched', { filter: 'watched' }],
			]) {
				const result = await topics.getSortedTopics({ uid: adminUid, sort: 'old',
					start: 0, stop: 1, ...extra });
				cases.push({ name, expected, actual: result.topics.map(item => Number(item.tid)) });
			}
			console.log(`SPOT_OLD_REGRESSION=${JSON.stringify({ fixture, cases })}`);
			for (const testCase of cases) {
				assert.deepStrictEqual(testCase.actual, testCase.expected, testCase.name);
			}
		});
	});

