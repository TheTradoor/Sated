use axum::{
    extract::{rejection::JsonRejection, DefaultBodyLimit, State},
    http::StatusCode,
    response::{IntoResponse, Response},
    routing::{get, post},
    Json, Router,
};
use deadpool_postgres::{Manager, Pool, Transaction};
use serde::{Deserialize, Serialize};
use std::{env, error::Error};
use tokio_postgres::NoTls;
use uuid::Uuid;

mod generated {
    include!(concat!(env!("OUT_DIR"), "/reserve.rs"));
}

#[derive(Clone, Copy)]
enum Mode {
    Sated,
    Rust,
    Sql,
}

#[derive(Clone)]
struct App {
    pool: Pool,
    mode: Mode,
    #[cfg(feature = "fault-injection")]
    exit_after_commit: Option<Uuid>,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Request {
    request_id: Uuid,
    sku: i32,
    quantity: i32,
}

#[derive(Serialize)]
struct Receipt {
    request_id: Uuid,
    sku: i32,
    quantity: i32,
    status: &'static str,
    remaining: i32,
}
#[derive(Serialize)]
struct Failure {
    error: &'static str,
}

enum Decision {
    Reserved(i32),
    Short(i32),
    Conflict,
    Unknown,
}

impl Decision {
    fn restored(status: &str, remaining: Option<i32>) -> Result<Self, ServiceError> {
        match (status, remaining) {
            ("reserved", Some(n)) => Ok(Self::Reserved(n)),
            ("out_of_stock", Some(n)) => Ok(Self::Short(n)),
            ("idempotency_conflict", None) => Ok(Self::Conflict),
            ("unknown_sku", None) => Ok(Self::Unknown),
            _ => Err(ServiceError::Invariant),
        }
    }
    fn reply(self, req: &Request) -> Response {
        let (code, status, remaining) = match self {
            Self::Reserved(n) => (StatusCode::CREATED, "reserved", n),
            Self::Short(n) => (StatusCode::CONFLICT, "out_of_stock", n),
            Self::Conflict => return error(StatusCode::CONFLICT, "idempotency_conflict"),
            Self::Unknown => return error(StatusCode::NOT_FOUND, "unknown_sku"),
        };
        (
            code,
            Json(Receipt {
                request_id: req.request_id,
                sku: req.sku,
                quantity: req.quantity,
                status,
                remaining,
            }),
        )
            .into_response()
    }
}
fn error(code: StatusCode, reason: &'static str) -> Response {
    (code, Json(Failure { error: reason })).into_response()
}

enum ServiceError {
    Db(tokio_postgres::Error),
    Pool,
    Invariant,
}
impl From<tokio_postgres::Error> for ServiceError {
    fn from(err: tokio_postgres::Error) -> Self {
        Self::Db(err)
    }
}
impl IntoResponse for ServiceError {
    fn into_response(self) -> Response {
        match self {
            Self::Invariant => error(StatusCode::INTERNAL_SERVER_ERROR, "policy_error"),
            Self::Db(err) => {
                eprintln!("reservation database error: {:?}", err.code());
                error(StatusCode::SERVICE_UNAVAILABLE, "database_unavailable")
            }
            Self::Pool => error(StatusCode::SERVICE_UNAVAILABLE, "database_unavailable"),
        }
    }
}

async fn apply(tx: &Transaction<'_>, mode: Mode, req: &Request) -> Result<Decision, ServiceError> {
    let lock = tx
        .prepare_cached("SELECT pg_advisory_xact_lock(hashtextextended($1::uuid::text,0))")
        .await?;
    tx.query_one(&lock, &[&req.request_id]).await?;
    let lookup = tx
        .prepare_cached(
            "SELECT sku,quantity,outcome,remaining FROM reservations WHERE request_id=$1",
        )
        .await?;
    if let Some(row) = tx.query_opt(&lookup, &[&req.request_id]).await? {
        if row.get::<_, i32>(0) != req.sku || row.get::<_, i32>(1) != req.quantity {
            return Ok(Decision::Conflict);
        }
        return Decision::restored(row.get(2), row.get(3));
    }
    let stock = tx
        .prepare_cached("SELECT available FROM inventory WHERE sku=$1 FOR UPDATE")
        .await?;
    let Some(row) = tx.query_opt(&stock, &[&req.sku]).await? else {
        return Ok(Decision::Unknown);
    };
    let available: i32 = row.get(0);
    let next = match mode {
        Mode::Sated => match generated::sated_rule(available as u64, req.quantity as u64) {
            Ok(n) => Some(i32::try_from(n).map_err(|_| ServiceError::Invariant)?),
            Err(1) => None,
            Err(_) => return Err(ServiceError::Invariant),
        },
        Mode::Rust => (available as u32)
            .checked_sub(req.quantity as u32)
            .map(|n| n as i32),
        Mode::Sql => return Err(ServiceError::Invariant),
    };
    let (outcome, remaining, decision) = if let Some(n) = next {
        let write = tx
            .prepare_cached("UPDATE inventory SET available=$2 WHERE sku=$1")
            .await?;
        tx.execute(&write, &[&req.sku, &n]).await?;
        ("reserved", n, Decision::Reserved(n))
    } else {
        ("out_of_stock", available, Decision::Short(available))
    };
    let log=tx.prepare_cached("INSERT INTO reservations(request_id,sku,quantity,outcome,remaining) VALUES ($1,$2,$3,$4,$5)").await?;
    tx.execute(
        &log,
        &[
            &req.request_id,
            &req.sku,
            &req.quantity,
            &outcome,
            &remaining,
        ],
    )
    .await?;
    Ok(decision)
}

async fn reserve(
    State(app): State<App>,
    payload: Result<Json<Request>, JsonRejection>,
) -> Result<Response, ServiceError> {
    let req = match payload {
        Ok(Json(v)) if v.sku > 0 && v.quantity > 0 => v,
        _ => return Ok(error(StatusCode::BAD_REQUEST, "invalid_request")),
    };
    let mut conn = app.pool.get().await.map_err(|_| ServiceError::Pool)?;
    let decision = match app.mode {
        Mode::Sql => {
            let call = conn
                .prepare_cached("SELECT result,balance FROM reserve_stock($1,$2,$3)")
                .await?;
            let row = conn
                .query_one(&call, &[&req.request_id, &req.sku, &req.quantity])
                .await?;
            Decision::restored(row.get(0), row.get(1))?
        }
        mode => {
            let tx = conn.transaction().await?;
            let result = apply(&tx, mode, &req).await?;
            tx.commit().await?;
            result
        }
    };
    #[cfg(feature = "fault-injection")]
    if app.exit_after_commit == Some(req.request_id) {
        std::process::exit(86);
    }
    Ok(decision.reply(&req))
}

#[tokio::main(worker_threads = 2)]
async fn main() -> Result<(), Box<dyn Error>> {
    let args: Vec<_> = env::args().skip(1).collect();
    if args.len() != 2 {
        return Err("usage: sated-stock-api <sated|rust|sql> <listen-address>".into());
    }
    let mode = match args[0].as_str() {
        "sated" => Mode::Sated,
        "rust" => Mode::Rust,
        "sql" => Mode::Sql,
        _ => return Err("unknown policy".into()),
    };
    let db = env::var("DATABASE_URL")?.parse::<tokio_postgres::Config>()?;
    let pool = Pool::builder(Manager::new(db, NoTls)).max_size(8).build()?;
    let conn = pool.get().await?;
    let isolation: String = conn
        .query_one("SHOW transaction_isolation", &[])
        .await?
        .get(0);
    if isolation != "read committed" {
        return Err("stock API requires READ COMMITTED".into());
    }
    drop(conn);
    let state = App {
        pool,
        mode,
        #[cfg(feature = "fault-injection")]
        exit_after_commit: env::var("STOCK_TEST_EXIT_AFTER_COMMIT")
            .ok()
            .map(|s| s.parse())
            .transpose()?,
    };
    let router = Router::new()
        .route("/health", get(|| async { StatusCode::NO_CONTENT }))
        .route("/reservations", post(reserve))
        .layer(DefaultBodyLimit::max(4096))
        .with_state(state);
    let listener = tokio::net::TcpListener::bind(&args[1]).await?;
    println!("Listening on {}", listener.local_addr()?);
    axum::serve(listener, router).await?;
    Ok(())
}
