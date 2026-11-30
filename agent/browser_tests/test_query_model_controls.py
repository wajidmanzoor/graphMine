"""Real browser checks for query limits, answer reuse and model filter counts."""

from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import Select, WebDriverWait
from test_workspace_loading import loading_browser, loading_server  # noqa: F401


def test_query_model_controls_and_published_schema(loading_browser, loading_server):
    browser = loading_browser
    loading_server.responses[0].release.set()
    browser.get(loading_server.url)
    wait = WebDriverWait(browser, 15)
    wait.until(lambda d: d.execute_script('return window.GraphMineWorkspace?.state.domains.length && !GraphMineWorkspace.state.busy'))
    browser.execute_script("""
      window.reviewQueries = [];
      const original = window.fetch, reply = data => Promise.resolve(new Response(JSON.stringify(data), {headers: {'Content-Type':'application/json'}}));
      window.fetch = (input, options) => {
        const path = String(input);
        if (path.endsWith('/api/database-sources')) return reply([{id:'review',name:'Yelp',sql_type:'postgres',entities:[],relationships:[]}]);
        if (path.endsWith('/database-sources/review/status')) return reply({neo4j:{connected:true},sql:{connected:true},connected:true});
        if (path.endsWith('/database-sources/review/datasets')) return reply([{id:'yelp',name:'Yelp',status:'ready',default_query:'',tables:[],schemas:[{platform:'neo4j',image_url:'/review-schema.svg'}]}]);
        if (path.includes('/database-sources/review/schema?')) return reply({entities:[{id:'review',label:'Review',properties:[{name:'text',type:'STRING'}]},{id:'business',label:'Business',properties:[{name:'name',type:'STRING'}]}],relationships:[{id:'reviews',label:'REVIEWS',source_entity:'review',target_entity:'business',properties:[]}]});
        if (path === '/review-schema.svg') return Promise.resolve(new Response('<svg xmlns="http://www.w3.org/2000/svg" width="300" height="100"><text x="10" y="30">Review → Business</text></svg>', {headers:{'Content-Type':'image/svg+xml'}}));
        if (path.endsWith('/api/query-models')) return reply({available:true,reuse_answers:true,can_administer:true,models:[{alias:'qwen',model_id:'fixture'}],
          defaults:{call_limit:10,batch_size:16,model_timeout_seconds:300},limits:{call_limit:100,batch_size:128,model_timeout_seconds:600},
          query_limits:{transaction_timeout_seconds:300,result_bytes:2147483648,semantic_bytes:67108864}});
        if (path.endsWith('/database-sources/review/queries')) {
          reviewQueries.push(JSON.parse(options.body));
          return reply({dataset:{id:'review-preview'},row_count:1,rows:[],rows_truncated:false,vertex_count:2,edge_count:1,elapsed_ms:50,
            filter_summary:{candidates:512,kept:61,dropped:451,returned:1,skipped_by_window:60},
            graph:{graph:{directed:true},vertices:[{id:1,label:'Ada'},{id:2,label:'Ben'}],edges:[{id:'e',source:1,target:2}]}});
        }
        return original(input, options);
      };
    """)
    browser.find_element(By.ID, 'open-database-workspace').click()
    wait.until(lambda d: d.execute_script("return document.getElementById('preview-cypher')?.disabled === false"))
    assert browser.find_element(By.ID, 'cypher-editor').get_attribute('value').startswith('MATCH')
    browser.execute_script("document.getElementById('query-model-example').click()")
    assert "SET n.summary = llm(" in browser.find_element(By.ID, 'cypher-editor').get_attribute('value')
    browser.execute_script("document.getElementById('open-query-models').click()")
    wait.until(lambda d: d.find_elements(By.ID, 'query-server-limits'))
    assert '300s' in browser.find_element(By.ID, 'query-server-limits').text
    assert '2,048' in browser.find_element(By.ID, 'query-server-limits').text or '2048' in browser.find_element(By.ID, 'query-server-limits').text
    reuse = browser.find_element(By.CSS_SELECTOR, '.workspace-model-fields input[type=checkbox]')
    assert reuse.is_selected()
    reuse.click()
    browser.find_element(By.XPATH, "//button[text()='Apply query settings']").click()
    browser.execute_script("document.getElementById('preview-cypher').click()")
    wait.until(lambda d: d.execute_script('return reviewQueries.length === 1') and 'kept' in d.find_element(By.ID, 'database-preview-count').text.lower())
    assert browser.execute_script('return reviewQueries[0].reuse_answers') is False
    assert '61 of 512' in browser.find_element(By.ID, 'database-preview-count').text
    for layout in ['circle', 'grid', 'bipartite']:
        Select(browser.find_element(By.CSS_SELECTOR, 'select[aria-label="Graph layout"]')).select_by_value(layout)
    assert browser.execute_script('return reviewQueries.length') == 1
    browser.execute_script("document.getElementById('open-dataset-schema').click()")
    wait.until(lambda d: d.execute_script("return document.querySelector('.workspace-schema-canvas')?._cyreg?.cy?.nodes().length === 2"))
    assert not browser.find_elements(By.CSS_SELECTOR, 'dialog #benchmark-schema-image')
    browser.find_element(By.CSS_SELECTOR, '.schema-source-notes > summary').click()
    browser.find_element(By.CSS_SELECTOR, '.workspace-published-schema > summary').click()
    wait.until(lambda d: d.execute_script("const i=document.querySelector('dialog #benchmark-schema-image');return i && !i.hidden && i.complete && i.naturalWidth > 0"))
    assert 'PropGBench' in browser.find_element(By.CSS_SELECTOR, 'dialog #benchmark-schema-image').get_attribute('alt')
