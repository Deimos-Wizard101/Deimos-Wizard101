//! Round-trip the OS keyring vault: write, read back, list, delete.
use wizlaunch::credential_store as store;

fn main() {
    let nick = "deimos-selftest";
    println!("write: {:?}", store::write_credential(nick, "user@example.com", "s3cret"));
    println!("has:   {}", store::has_credential(nick));
    match store::read_credential(nick) {
        Ok((u, p)) => println!("read:  username={u} password={p}"),
        Err(e) => println!("read FAILED: {e}"),
    }
    println!("list:  {:?}", store::list_credential_nicknames());
    println!("delete:{:?}", store::delete_credential(nick));
    println!("has after delete: {}", store::has_credential(nick));
}
