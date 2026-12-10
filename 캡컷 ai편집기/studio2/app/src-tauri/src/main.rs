// 콘솔 창 없이 실행 (Windows)
#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

fn main() {
    edge_studio_lib::run()
}
