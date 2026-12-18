use axum::{routing::get, Router};

async fn list_servers() {}

/** Gets one server by id. */
#[get("/servers/{id}")]
pub async fn get_server() {}

pub fn router() -> Router {
    Router::new().route("/servers", get(list_servers))
}
